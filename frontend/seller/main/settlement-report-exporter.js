const encoder = new TextEncoder();
const xlsxType = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

function dateKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

export function reportPeriod(kind, dateValue) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateValue);
  if (!match) throw new Error("Choose a valid report date.");
  const selected = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  if (dateKey(selected) !== dateValue) throw new Error("Choose a valid report date.");

  const start = new Date(selected);
  if (kind === "weekly") start.setDate(start.getDate() - ((start.getDay() + 1) % 7)); // Saturday
  else if (kind === "monthly") start.setDate(1);
  else if (kind !== "daily") throw new Error("Unknown report period.");

  const end = new Date(start);
  if (kind === "daily") end.setDate(end.getDate() + 1);
  if (kind === "weekly") end.setDate(end.getDate() + 7);
  if (kind === "monthly") end.setMonth(end.getMonth() + 1);
  const lastDay = new Date(end);
  lastDay.setDate(lastDay.getDate() - 1);
  const label = kind === "daily" ? dateKey(start)
    : kind === "monthly" ? dateKey(start).slice(0, 7)
      : `${dateKey(start)} to ${dateKey(lastDay)}`;
  const filePeriod = kind === "weekly" ? `${dateKey(start)}_to_${dateKey(lastDay)}` : label;
  return { start, end, label, filePeriod };
}

function xml(value) {
  return String(value ?? "").replace(/[\x00-\x08\x0B\x0C\x0E-\x1F]/g, "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&apos;");
}

function textCell(address, value, style = 0) {
  return `<c r="${address}" s="${style}" t="inlineStr"><is><t>${xml(value)}</t></is></c>`;
}

function numberCell(address, value, style = 3) {
  return `<c r="${address}" s="${style}"><v>${Number(value) || 0}</v></c>`;
}

function excelDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const wallTime = Date.UTC(date.getFullYear(), date.getMonth(), date.getDate(), date.getHours(), date.getMinutes(), date.getSeconds());
  return wallTime / 86400000 + 25569;
}

function worksheet({ kind, period, storeName, rows, total }) {
  const firstDataRow = 10;
  const lastDataRow = firstDataRow + rows.length - 1;
  const totalRow = firstDataRow + Math.max(rows.length, 1);
  const header = ["Settlement ref", "Order ref", "Customer", "Product SKU", "Product", "Product value (IQD)", "Delivery fee (IQD)", "Amount received (IQD)", "Confirmed at"];
  const sheetRows = [
    `<row r="1">${textCell("A1", "Wasl settlement report", 1)}</row>`,
    `<row r="2">${textCell("A2", "Store")}${textCell("B2", storeName)}</row>`,
    `<row r="3">${textCell("A3", "Report")}${textCell("B3", `${kind[0].toUpperCase()}${kind.slice(1)}: ${period.label}`)}</row>`,
    `<row r="4">${textCell("A4", "From")}${textCell("B4", dateKey(period.start))}</row>`,
    `<row r="5">${textCell("A5", "Through")}${textCell("B5", dateKey(new Date(period.end.getFullYear(), period.end.getMonth(), period.end.getDate() - 1)))}</row>`,
    `<row r="6">${textCell("A6", "Settlements")}${numberCell("B6", rows.length, 0)}</row>`,
    `<row r="7">${textCell("A7", "Total received (IQD)")}${numberCell("B7", total)}</row>`,
    `<row r="9">${header.map((name, i) => textCell(`${"ABCDEFGHI"[i]}9`, name, 2)).join("")}</row>`
  ];
  rows.forEach((entry, index) => {
    const row = firstDataRow + index;
    const confirmed = excelDate(entry.receipt.confirmedAt);
    sheetRows.push(`<row r="${row}">` +
      textCell(`A${row}`, entry.receipt.reference) +
      textCell(`B${row}`, entry.receipt.orderRef) +
      textCell(`C${row}`, entry.order?.customer) +
      textCell(`D${row}`, entry.product?.sku) +
      textCell(`E${row}`, entry.product?.name) +
      numberCell(`F${row}`, entry.order?.productValueIqd) +
      numberCell(`G${row}`, entry.order?.deliveryFeeIqd) +
      numberCell(`H${row}`, entry.receipt.amountIqd) +
      (confirmed === null ? textCell(`I${row}`, "") : numberCell(`I${row}`, confirmed, 4)) +
      "</row>");
  });
  if (!rows.length) sheetRows.push(`<row r="10">${textCell("A10", "No settlements for this period.")}</row>`);
  sheetRows.push(`<row r="${totalRow}">${textCell(`G${totalRow}`, "Total received", 1)}${numberCell(`H${totalRow}`, total)}</row>`);

  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
    `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">` +
    `<dimension ref="A1:I${totalRow}"/><sheetViews><sheetView workbookViewId="0"><pane ySplit="9" topLeftCell="A10" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>` +
    `<sheetFormatPr defaultRowHeight="15"/><cols><col min="1" max="2" width="21" customWidth="1"/><col min="3" max="3" width="22" customWidth="1"/><col min="4" max="4" width="18" customWidth="1"/><col min="5" max="5" width="26" customWidth="1"/><col min="6" max="8" width="23" customWidth="1"/><col min="9" max="9" width="22" customWidth="1"/></cols>` +
    `<sheetData>${sheetRows.join("")}</sheetData>` +
    (rows.length ? `<autoFilter ref="A9:I${lastDataRow}"/>` : "") +
    `</worksheet>`;
}

const styles = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0"/><numFmt numFmtId="165" formatCode="yyyy-mm-dd hh:mm"/></numFmts><fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="14"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0E654F"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="2" fillId="2" borderId="0" xfId="0" applyFill="1" applyFont="1"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;

const crcTable = Array.from({ length: 256 }, (_, index) => {
  let crc = index;
  for (let bit = 0; bit < 8; bit++) crc = crc & 1 ? 0xEDB88320 ^ (crc >>> 1) : crc >>> 1;
  return crc >>> 0;
});

function crc32(bytes) {
  let crc = 0xFFFFFFFF;
  for (const byte of bytes) crc = crcTable[(crc ^ byte) & 255] ^ (crc >>> 8);
  return (crc ^ 0xFFFFFFFF) >>> 0;
}

function zip(files) {
  const entries = files.map(([name, contents]) => {
    const nameBytes = encoder.encode(name);
    const data = encoder.encode(contents);
    return { nameBytes, data, crc: crc32(data) };
  });
  const localSize = entries.reduce((sum, entry) => sum + 30 + entry.nameBytes.length + entry.data.length, 0);
  const centralSize = entries.reduce((sum, entry) => sum + 46 + entry.nameBytes.length, 0);
  const output = new Uint8Array(localSize + centralSize + 22);
  const view = new DataView(output.buffer);
  let offset = 0;
  const u16 = (value) => { view.setUint16(offset, value, true); offset += 2; };
  const u32 = (value) => { view.setUint32(offset, value, true); offset += 4; };
  for (const entry of entries) {
    entry.offset = offset;
    u32(0x04034B50); u16(20); u16(0x0800); u16(0); u16(0); u16(0);
    u32(entry.crc); u32(entry.data.length); u32(entry.data.length);
    u16(entry.nameBytes.length); u16(0);
    output.set(entry.nameBytes, offset); offset += entry.nameBytes.length;
    output.set(entry.data, offset); offset += entry.data.length;
  }
  const centralOffset = offset;
  for (const entry of entries) {
    u32(0x02014B50); u16(20); u16(20); u16(0x0800); u16(0); u16(0); u16(0);
    u32(entry.crc); u32(entry.data.length); u32(entry.data.length);
    u16(entry.nameBytes.length); u16(0); u16(0); u16(0); u16(0); u32(0); u32(entry.offset);
    output.set(entry.nameBytes, offset); offset += entry.nameBytes.length;
  }
  const centralLength = offset - centralOffset;
  u32(0x06054B50); u16(0); u16(0); u16(entries.length); u16(entries.length);
  u32(centralLength); u32(centralOffset); u16(0);
  return output;
}

export function buildSettlementReport({ kind, dateValue, storeName, receipts, orders, products }) {
  const period = reportPeriod(kind, dateValue);
  const ordersByRef = new Map(orders.map((order) => [order.reference, order]));
  const productsById = new Map(products.map((product) => [product.id, product]));
  const rows = receipts.filter((receipt) => {
    const time = new Date(receipt.confirmedAt).getTime();
    return Number.isFinite(time) && time >= period.start.getTime() && time < period.end.getTime();
  }).sort((a, b) => new Date(b.confirmedAt) - new Date(a.confirmedAt)).map((receipt) => {
    const order = receipt.order ?? ordersByRef.get(receipt.orderRef);
    return { receipt, order, product: productsById.get(order?.productId) };
  });
  const total = rows.reduce((sum, entry) => sum + (Number(entry.receipt.amountIqd) || 0), 0);
  const sheet = worksheet({ kind, period, storeName, rows, total });
  const files = [
    ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>`],
    ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ["xl/workbook.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Settlements" sheetId="1" r:id="rId1"/></sheets></workbook>`],
    ["xl/_rels/workbook.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`],
    ["xl/styles.xml", styles],
    ["xl/worksheets/sheet1.xml", sheet]
  ];
  return { bytes: zip(files), type: xlsxType, filename: `wasl-settlements-${kind}-${period.filePeriod}.xlsx`, count: rows.length, total };
}
