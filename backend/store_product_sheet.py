"""Adding many products at once from a sheet (Excel .xlsx, or .csv), on the seller site.

GET  /api/store/products/sheet-template  The Mooda sheet to fill in, with menus.
POST /api/store/products/import          The filled sheet as the body. With ?check=true it only
                                         checks it; without, when nothing is wrong, it adds every
                                         product in one go (all or none).

One row is one product, or one colour and/or size of a product: rows with the same SKU are one
product. Sizes are clothes sizes (Small to XLarge) or shoe sizes (35 to 46), as the category
takes; clothes sizes need the measurements the category asks for (store_helpers). Name, price, "For", category and description come from the product's first row; its
other rows may leave them empty. Every product is checked by the same rules as the product form
(CreateProductRequest). Photos are added afterwards, one by one, from each product's Edit.
"""

import csv
import io
import re
import threading
import zipfile
from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission
from backend.push import notify_new_products
from backend.sale_limits import price_problem, sale_limits
from backend.sheet_file import TooMuchInside, open_sheet_file
from backend.store_helpers import (
    COLORS,
    SHOE_SIZES,
    SIZES,
    lock_active_store,
    record_store_activity,
)
from backend.store_products import (
    CreateProductRequest,
    checked_measurements,
    dump_colors,
    dump_sizes,
)
from backend.store_reports import XLSX_TYPE, put_cell

router = APIRouter(prefix="/api/store", tags=["store"])

MAX_FILE_BYTES = 2 * 1024 * 1024
# An .xlsx is a zip: what it may hold once unpacked (a 200-product sheet is under 1 MB).
MAX_UNZIPPED_BYTES = 40 * 1024 * 1024
MAX_ROWS = 2000
# How far into a sheet the reader looks. A sheet file says its own size, and the reader fills
# every missing cell up to it, so a few-KB file claiming 16,384 columns and a million rows
# would keep the server busy for an hour: only this many columns and rows are read.
SHEET_COLUMNS = 40
SHEET_ROWS = 20_000
MAX_PRODUCTS = 500
MAX_ERRORS = 50
TEMPLATE_ROWS = 1000

# (key, the column's title in the sheet), in the sheet's order.
COLUMNS = [
    ("sku", "SKU"),
    ("name", "Name"),
    ("price", "Price (IQD)"),
    ("for", "For"),
    ("category", "Category"),
    ("description", "Description"),
    ("colour", "Colour"),
    ("size", "Size"),
    ("stock", "Stock"),
    ("length", "Length (cm)"),
    ("width", "Waist (cm)"),
    ("chest", "Chest (cm)"),
    ("sleeve", "Sleeve (cm)"),
    ("shoulder", "Shoulder (cm)"),
]
TITLES = dict(COLUMNS)
WIDTHS = [14, 28, 13, 10, 20, 34, 13, 10, 8, 12, 12, 12, 12, 13]
REQUIRED = ("sku", "name", "price", "for", "category", "stock")
# Read from a product's first row; its other rows leave them empty or the same.
PRODUCT_FIELDS = ("name", "price", "for", "category", "description")
MEASUREMENTS = ("length", "width", "chest", "sleeve", "shoulder")
OTHER_TITLES = {
    "color": "colour",
    "gender": "for",
    "quantity": "stock",
    "qty": "stock",
    # Older sheets.
    "waist": "width",
}

GENDERS = {
    "women": "women",
    "woman": "women",
    "men": "men",
    "man": "men",
    "unisex": "unisex",
    "نسائي": "women",
    "نساء": "women",
    "رجالي": "men",
    "رجال": "men",
    "للجنسين": "unisex",
}
SIZE_NAMES = (
    {size.lower(): size for size in SIZES}
    | {
        "s": "Small",
        "m": "Medium",
        "l": "Large",
        "xl": "XLarge",
        "x-large": "XLarge",
        "x large": "XLarge",
        "extra large": "XLarge",
    }
    | {size: size for size in SHOE_SIZES}
)
COLOR_NAMES = {color.lower(): color for color in COLORS} | {
    "gray": "Grey",
    "multicolor": "Multicolour",
}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)
CANT_READ = "This file can't be read. Upload the Mooda sheet as .xlsx (or .csv)."
TOO_MUCH_INSIDE = "This sheet has too much formatting. Copy your products into a new Mooda sheet."
# Reading a sheet takes memory, so only this many are read at the same time.
SHEETS_AT_ONCE = 2
_reading = threading.BoundedSemaphore(SHEETS_AT_ONCE)


class SheetError(Exception):
    """The file as a whole can't be used (not a sheet, too big, no SKU column...)."""


class RowProblem(Exception):
    """One cell is wrong; the message names it."""


# Reading the file.


def read_rows(data: bytes) -> list[tuple[int, list]]:
    """(row number, cells) for each row with anything in it, the title row first."""
    if data.startswith(b"PK\x03\x04"):
        rows = xlsx_rows(data)
    elif data.startswith(b"\xd0\xcf\x11\xe0"):
        raise SheetError(
            "This is an old Excel file (.xls). In Excel choose File, Save As, "
            "Excel Workbook (.xlsx), then upload that."
        )
    else:
        rows = csv_rows(data)
    kept = [(number, cells) for number, cells in rows if any(text(cell) for cell in cells)]
    if len(kept) > MAX_ROWS + 1:
        raise SheetError(f"A sheet can have up to {MAX_ROWS} rows. Split it into two sheets.")
    return kept


def xlsx_rows(data: bytes) -> list[tuple[int, list]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            unzipped = sum(entry.file_size for entry in archive.infolist())
    except zipfile.BadZipFile:
        raise SheetError(CANT_READ) from None
    if unzipped > MAX_UNZIPPED_BYTES:
        raise SheetError("This sheet is too large. Keep only the products' rows.")
    try:
        book = open_sheet_file(data)
    except TooMuchInside:
        raise SheetError(TOO_MUCH_INSIDE) from None
    except Exception:
        raise SheetError(CANT_READ) from None
    try:
        sheet = book["Products"] if "Products" in book.sheetnames else book.worksheets[0]
        rows, filled = [], 0
        cells_by_row = sheet.iter_rows(
            max_col=SHEET_COLUMNS, max_row=SHEET_ROWS + 1, values_only=True
        )
        for number, cells in enumerate(cells_by_row, start=1):
            if number > SHEET_ROWS:
                if any(text(cell) for cell in cells):
                    raise SheetError(
                        f"A sheet can have up to {SHEET_ROWS:,} rows, empty ones included. "
                        "Delete the empty rows between the products."
                    )
                break
            if any(text(cell) for cell in cells):
                filled += 1
                if filled > MAX_ROWS + 1:
                    break
                rows.append((number, list(cells)))
        return rows
    except SheetError:
        raise
    except TooMuchInside:
        raise SheetError(TOO_MUCH_INSIDE) from None
    except Exception:
        raise SheetError(CANT_READ) from None
    finally:
        book.close()


def csv_rows(data: bytes) -> list[tuple[int, list]]:
    # Excel saves "CSV UTF-8" with a BOM; plain "CSV" on Arabic Windows is Windows-1256.
    for encoding in ("utf-8-sig", "cp1256"):
        try:
            content = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise SheetError(CANT_READ)
    if "\x00" in content:
        raise SheetError(CANT_READ)
    # Excel separates with "," or, in some languages' settings, ";". The title row has no
    # commas of its own, so the most common of the two there is the separator.
    title_row = content.lstrip().split("\n", 1)[0]
    delimiter = max((",", ";", "\t"), key=title_row.count)
    rows = []
    reader = csv.reader(io.StringIO(content), delimiter=delimiter)
    for number, cells in enumerate(reader, start=1):
        rows.append((number, cells))
        if len(rows) > MAX_ROWS * 3:
            break
    return rows


# Reading cells.


def text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def whole_number(value, what: str) -> int:
    if isinstance(value, bool):
        raise RowProblem(f"{what} must be a whole number, like 15000.")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not value.is_integer():
            raise RowProblem(f"{what} must be a whole number, like 15000.")
        number = int(value)
    else:
        typed = text(value).translate(DIGITS).replace(",", "").replace(" ", "")
        if not re.fullmatch(r"\d{1,12}", typed):
            raise RowProblem(f"{what} must be a whole number, like 15000.")
        number = int(typed)
    if number < 0:
        raise RowProblem(f"{what} can't be below 0.")
    return number


def centimetres(value, what: str) -> float | None:
    wrong = f"{what} must be centimetres between 1 and 500, like 72.5."
    if isinstance(value, bool):
        raise RowProblem(wrong)
    if isinstance(value, int | float):
        number = float(value)
    else:
        typed = text(value).translate(DIGITS).replace(",", ".")
        if not typed:
            return None
        if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", typed):
            raise RowProblem(wrong)
        number = float(typed)
    if not 0 < number <= 500:
        raise RowProblem(wrong)
    return number


def same(first, other) -> bool:
    def plain(value):
        return re.sub(r"[\s,]", "", text(value).translate(DIGITS)).lower()

    return plain(first) == plain(other)


def column_keys(cells: list) -> dict[str, int]:
    """Each column's key by its title: "Price (IQD)" and "price" are both "price"."""
    keys = {}
    for index, cell in enumerate(cells):
        title = re.sub(r"\(.*?\)", "", text(cell)).replace("*", "").strip().lower()
        key = OTHER_TITLES.get(title, title)
        if key in TITLES and key not in keys:
            keys[key] = index
    missing = [TITLES[key] for key in REQUIRED if key not in keys]
    if missing:
        raise SheetError(
            f"The sheet's first row has no {', '.join(missing)} column. "
            "Use the Mooda sheet and keep its first row as it is."
        )
    return keys


def category_lookup(categories) -> dict[str, str]:
    """Each category by its English name, Arabic name or id, lower case."""
    lookup = {}
    for category_id, name_en, name_ar, *_size_type in categories:
        for name in (category_id, name_en, name_ar):
            lookup[str(name).strip().lower()] = category_id
    return lookup


# Rows into products.


def read_products(
    rows: list[tuple[int, list]],
    categories: dict[str, str],
    size_types: dict[str, str] | None = None,
):
    """The products' requests ({"row", "request", "measurements"}) and the problems
    ({"row", "message"}). size_types: each category id's size type."""
    if not rows:
        raise SheetError("The sheet is empty. Fill in the Mooda sheet, then upload it.")
    keys = column_keys(rows[0][1])
    errors = []
    found: dict[str, dict] = {}

    def problem(row: int, message: str) -> None:
        errors.append({"row": row, "message": message})

    for number, cells in rows[1:]:

        def cell(key):
            index = keys.get(key)
            return cells[index] if index is not None and index < len(cells) else None

        sku = text(cell("sku"))
        if not sku:
            problem(number, "SKU is empty. Each row needs its product's SKU.")
            continue
        product = found.get(sku.lower())
        if product is None:
            if len(found) >= MAX_PRODUCTS:
                problem(number, f"A sheet can add up to {MAX_PRODUCTS} products at a time.")
                break
            product = {"row": number, "sku": sku, "lines": [], "bad": False}
            product["first"] = {field: cell(field) for field in PRODUCT_FIELDS}
            found[sku.lower()] = product
            try:
                read_details(product, categories)
                product["sizeType"] = (size_types or {}).get(product["category"])
            except RowProblem as error:
                product["bad"] = True
                problem(number, str(error))
        else:
            for field in PRODUCT_FIELDS:
                if text(cell(field)) and not same(cell(field), product["first"][field]):
                    product["bad"] = True
                    problem(
                        number,
                        f"{TITLES[field]} isn't the same as on row {product['row']} (SKU {sku}). "
                        "Leave it empty after the product's first row.",
                    )
        try:
            product["lines"].append(read_line(number, cell))
        except RowProblem as error:
            product["bad"] = True
            problem(number, str(error))

    products = []
    for product in found.values():
        if product["bad"]:
            continue
        try:
            request, measurements = build_request(product)
        except RowProblem as error:
            problem(product["row"], f"SKU {product['sku']}: {error}")
            continue
        products.append({"row": product["row"], "request": request, "measurements": measurements})
    errors.sort(key=lambda error: error["row"])
    return products, errors


def read_details(product: dict, categories: dict[str, str]) -> None:
    first = product["first"]
    product["name"] = text(first["name"])
    if not product["name"]:
        raise RowProblem("Name is empty.")
    if not text(first["price"]):
        raise RowProblem("Price is empty.")
    product["price"] = whole_number(first["price"], "Price")
    gender = GENDERS.get(text(first["for"]).lower())
    if gender is None:
        raise RowProblem("For must be Women, Men or Unisex.")
    product["gender"] = gender
    category = categories.get(text(first["category"]).lower())
    if category is None:
        raise RowProblem("Category must be one from the sheet's list.")
    product["category"] = category
    product["description"] = text(first["description"])


def read_line(number: int, cell) -> dict:
    color = text(cell("colour"))
    if color and color.lower() not in COLOR_NAMES:
        raise RowProblem(f'"{color}" isn\'t a colour from the list.')
    size = text(cell("size"))
    if size and size.lower() not in SIZE_NAMES:
        raise RowProblem(
            f'"{size}" isn\'t a size. Use Small, Medium, Large or XLarge, or a shoe size from '
            "35 to 46."
        )
    stock = whole_number(cell("stock"), "Stock") if text(cell("stock")) else 0
    # The ones given; which are needed depends on the category.
    measures = {key: centimetres(cell(key), TITLES[key]) for key in MEASUREMENTS}
    measures = {key: value for key, value in measures.items() if value is not None} or None
    return {
        "row": number,
        "color": COLOR_NAMES[color.lower()] if color else None,
        "size": SIZE_NAMES[size.lower()] if size else None,
        "stock": stock,
        "measures": measures,
    }


def build_request(product: dict) -> tuple[CreateProductRequest, dict | None]:
    """The product's request and the size measurements to save."""
    lines = product["lines"]
    has_colors = any(line["color"] for line in lines)
    has_sizes = any(line["size"] for line in lines)
    if has_colors and not all(line["color"] for line in lines):
        raise RowProblem("give every row of this product a colour, or none of them.")
    if has_sizes and not all(line["size"] for line in lines):
        raise RowProblem("give every row of this product a size, or none of them.")
    shoes = has_sizes and lines[0]["size"] in SHOE_SIZES
    names = SHOE_SIZES if shoes else SIZES
    if has_sizes and not all(line["size"] in names for line in lines):
        raise RowProblem(
            "give it clothes sizes (Small to XLarge) or shoe sizes (35 to 46), not both."
        )
    seen = {}
    for line in lines:
        pair = (line["color"], line["size"])
        if pair in seen:
            twice = " ".join(part for part in pair if part) or "the product"
            raise RowProblem(f"{twice} is on rows {seen[pair]} and {line['row']}; keep one.")
        seen[pair] = line["row"]

    def size_stock(chosen):
        return {
            size: sum(line["stock"] for line in chosen if line["size"] == size) for size in names
        }

    payload = {
        "name": product["name"],
        "sku": product["sku"],
        "priceIqd": product["price"],
        "description": product["description"],
        "categoryId": product["category"],
        "gender": product["gender"],
        "stock": sum(line["stock"] for line in lines),
    }
    if has_colors:
        colors = list(dict.fromkeys(line["color"] for line in lines))
        payload["colorStock"] = [
            {
                "color": color,
                "stock": sum(line["stock"] for line in lines if line["color"] == color),
                "sizeStock": (
                    size_stock([line for line in lines if line["color"] == color])
                    if has_sizes
                    else None
                ),
            }
            for color in colors
        ]
    if has_sizes:
        payload["sizeStock"] = size_stock(lines)
    if has_sizes and not shoes:
        measurements = {}
        for size in SIZES:
            given = [line for line in lines if line["size"] == size and line["measures"]]
            for line in given[1:]:
                if line["measures"] != given[0]["measures"]:
                    raise RowProblem(
                        f"{size} has different measurements on rows {given[0]['row']} and "
                        f"{line['row']}; give them once."
                    )
            measurements[size] = given[0]["measures"] if given else None
        payload["sizeMeasurements"] = measurements
    try:
        request = CreateProductRequest(**payload)
        measurements = checked_measurements(
            dump_sizes(request.sizeStock),
            request.sizeMeasurements.model_dump() if request.sizeMeasurements else None,
            product.get("sizeType"),
        )
        return request, measurements
    except ValueError as error:
        if not isinstance(error, ValidationError):
            raise RowProblem(str(error)) from None
        first = error.errors()[0]
        message = str(first.get("msg", "")).removeprefix("Value error, ")
        field = next((str(part) for part in first.get("loc", ()) if isinstance(part, str)), "")
        names = {"name": "Name", "sku": "SKU", "description": "Description"}
        raise RowProblem(f"{names[field]}: {message}" if field in names else message) from None


# The database.


def product_data(request: CreateProductRequest, measurements: dict | None, created_at: str) -> dict:
    """The same fields as a product added with the form (store_products.create_product)."""
    return {
        "name": request.name,
        "sku": request.sku,
        "priceIqd": request.priceIqd,
        "stock": request.stock,
        "sizeStock": dump_sizes(request.sizeStock),
        "sizeMeasurements": measurements,
        "colorStock": dump_colors(request.colorStock),
        "description": request.description,
        "categoryId": request.categoryId,
        "gender": request.gender,
        "imageUrl": None,
        "createdAt": created_at,
    }


def import_sheet(data: bytes, identity: dict, *, check: bool) -> dict:
    if not _reading.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Other sheets are being read right now. Try again in a few seconds.",
            headers={"Retry-After": "5"},
        )
    try:
        rows = read_rows(data)
    except SheetError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    finally:
        _reading.release()

    with open_database() as connection:
        with connection.cursor() as cursor:
            # "update": waits for product saves, so no other save can take a SKU meanwhile.
            lock_active_store(cursor, identity["store_id"], lock="share" if check else "update")
            cursor.execute("SELECT id, name_en, name_ar, size_type FROM wasl_categories")
            categories = cursor.fetchall()
            size_types = {row[0]: row[3] for row in categories}
            try:
                products, errors = read_products(rows, category_lookup(categories), size_types)
            except SheetError as error:
                raise HTTPException(status_code=400, detail=str(error)) from None
            if not products and not errors:
                raise HTTPException(
                    status_code=400, detail="The sheet has no products under its first row."
                )

            cursor.execute(
                """
                SELECT lower(sku) FROM wasl_products
                WHERE store_id = %s AND lower(sku) = ANY(%s)
                """,
                (identity["store_id"], [item["request"].sku.lower() for item in products]),
            )
            taken = {sku for (sku,) in cursor.fetchall()}
            for item in products:
                if item["request"].sku.lower() in taken:
                    errors.append(
                        {
                            "row": item["row"],
                            "message": f"SKU {item['request'].sku} is already one of your "
                            "products (or in Deleted). Change it in the sheet.",
                        }
                    )
            limits = sale_limits(cursor)
            for item in products:
                problem = price_problem(limits, item["request"].priceIqd)
                if problem:
                    errors.append({"row": item["row"], "message": problem})
            products = [
                item
                for item in products
                if item["request"].sku.lower() not in taken
                and not price_problem(limits, item["request"].priceIqd)
            ]
            errors.sort(key=lambda error: error["row"])

            requests = [item["request"] for item in products]
            result = {
                "products": len(requests),
                "withColours": sum(1 for request in requests if request.colorStock),
                "withSizes": sum(1 for request in requests if request.sizeStock),
                "stock": sum(request.stock for request in requests),
                "errors": errors[:MAX_ERRORS],
                "moreErrors": max(0, len(errors) - MAX_ERRORS),
                "added": 0,
            }
            if check or errors:
                return result

            created_at = datetime.now(timezone.utc).isoformat()
            try:
                cursor.executemany(
                    "INSERT INTO wasl_products (store_id, id, data) VALUES (%s, %s, %s)",
                    [
                        (
                            identity["store_id"],
                            str(uuid4()),
                            Jsonb(product_data(item["request"], item["measurements"], created_at)),
                        )
                        for item in products
                    ],
                )
            except UniqueViolation:
                # The database's one-SKU-per-store rule; nothing is added.
                raise HTTPException(
                    status_code=409,
                    detail="One of these SKUs was just added. Check the sheet again.",
                ) from None
            skus = ", ".join(request.sku for request in requests[:20])
            record_store_activity(
                cursor,
                identity,
                "Products added from a sheet",
                f"{len(requests)} products, {result['stock']} in stock: {skus}"
                + (" and more." if len(requests) > 20 else "."),
            )
            result["added"] = len(requests)
    return result


@router.post("/products/import")
async def import_products(
    request: Request,
    background_tasks: BackgroundTasks,
    check: bool = Query(False),
    identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS)),
):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="The sheet must be under 2 MB.")
        data.extend(chunk)
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty.")

    result = await run_in_threadpool(import_sheet, bytes(data), identity, check=check)
    if result["added"] and result["stock"] > 0:
        background_tasks.add_task(notify_new_products, identity["store_id"])
    return result


# The empty sheet.


def build_template(categories) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Products"
    header_font = Font(bold=True, color="FFFFFFFF")
    header_fill = PatternFill("solid", fgColor="FF0C1736")
    for column, (_key, title) in enumerate(COLUMNS, start=1):
        cell = sheet.cell(1, column, title)
        cell.font, cell.fill = header_font, header_fill
        sheet.column_dimensions[cell.column_letter].width = WIDTHS[column - 1]
    sheet.freeze_panes = "A2"

    # The menus' choices, on a hidden sheet.
    lists = book.create_sheet("Lists")
    choices = {
        "A": ["Women", "Men", "Unisex"],
        "B": [category[1] for category in categories],
        "C": list(COLORS),
        "D": list(SIZES) + list(SHOE_SIZES),
    }
    for letter, values in choices.items():
        for row, value in enumerate(values, start=1):
            put_cell(lists, row, ord(letter) - 64, value)
    lists.sheet_state = "hidden"
    last = TEMPLATE_ROWS + 1
    for column, letter in (("D", "A"), ("E", "B"), ("G", "C"), ("H", "D")):
        count = max(1, len(choices[letter]))
        menu = DataValidation(
            type="list",
            formula1=f"=Lists!${letter}$1:${letter}${count}",
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Choose from the list",
            error="Choose one from the list (click the arrow on the cell).",
        )
        sheet.add_data_validation(menu)
        menu.add(f"{column}2:{column}{last}")

    # The notes run across the empty cells to their right; the example below uses the
    # Products sheet's columns.
    help_sheet = book.create_sheet("How to fill", 1)
    for column, width in enumerate(WIDTHS, start=1):
        help_sheet.column_dimensions[sheet.cell(1, column).column_letter].width = width
    lines = [
        "How to fill the Products sheet",
        "",
        "One row is one product. A product in several colours or sizes takes one row for each "
        "colour, size, or colour and size, all with the same SKU.",
        "Name, Price, For and Category are needed; Description is optional. Fill them on the "
        "product's first row only; its other rows leave them empty.",
        "For, Category, Colour and Size: click the cell and choose from its list.",
        "Stock: how many are in stock on that row. Empty means 0.",
        "Size: Small to XLarge for clothes, 35 to 46 for shoes, as the category takes.",
        "Clothes sizes need measurements in cm for each size with stock: tops Length, Chest, "
        "Sleeve and Shoulder; trousers Length and Waist; shoes none. Give them on one row of "
        "that size; the other colours share them.",
        "Products already on the site can't be added again: each SKU must be new.",
        "Nothing is added while any row has a problem. The site lists each problem with its "
        "row number.",
        "Photos: after adding, open each product's Edit on the site and add its photo.",
        "",
        "Example (the rows you'd type on the Products sheet):",
    ]
    for row, line in enumerate(lines, start=1):
        put_cell(help_sheet, row, 1, line)
    help_sheet["A1"].font = Font(bold=True, size=14)
    category = categories[0][1] if categories else ""
    example = [
        [title for _key, title in COLUMNS],
        ["TS-001", "Plain T-shirt", 15000, "Men", category, "Cotton", "", "", 20],
        ["DR-002", "Summer dress", 35000, "Women", category, "", "Black", "Small", 3]
        + [90, "", 88, 20, 36],
        ["DR-002", "", "", "", "", "", "Black", "Medium", 5, 92, "", 92, 21, 37],
        ["DR-002", "", "", "", "", "", "Red", "Small", 2],
        ["DR-002", "", "", "", "", "", "Red", "Medium", 0],
    ]
    start = len(lines) + 1
    for offset, values in enumerate(example):
        for column, value in enumerate(values, start=1):
            cell = put_cell(help_sheet, start + offset, column, value)
            if offset == 0:
                cell.font = Font(bold=True)

    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


@router.get("/products/sheet-template")
def get_sheet_template(_identity: dict = Depends(require_permission(Permission.MANAGE_PRODUCTS))):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, name_en, name_ar FROM wasl_categories ORDER BY position")
            categories = cursor.fetchall()
    return Response(
        build_template(categories),
        media_type=XLSX_TYPE,
        headers={"Content-Disposition": 'attachment; filename="mooda-products-sheet.xlsx"'},
    )
