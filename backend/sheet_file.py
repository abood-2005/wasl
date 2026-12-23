"""Opens a seller's Excel sheet without letting it fill the API's memory.

An .xlsx is a zip of XML parts, and a small file can hold a huge one. The Excel reader
(openpyxl) keeps some parts whole in memory, and of the others it keeps each row until the row
ends, at up to 75 times their size. So every part is first read piece by piece, keeping nothing
but counts, and refused when the reader would have to hold too much of it at once.
"""

import io
import zipfile
from xml.parsers import expat

from openpyxl.reader.excel import ExcelReader
from openpyxl.xml.constants import SHEET_MAIN_NS

# The parts read whole (the looks, the list of sheets...), together, once unpacked. The Mooda
# sheet's are under 30 KB; an old workbook's with thousands of looks is a few hundred.
MOST_WHOLE_BYTES = 2 * 1024 * 1024
# Tags and attributes held at once: all of a part read whole, or one row. A row can have 16,384
# cells.
MOST_HELD = 100_000
# Letters held at once, and in one part.
MOST_HELD_TEXT = 2_000_000
MOST_TEXT = 10_000_000
# The reader lets go of these as each one ends, but keeps a small empty tag. An Excel sheet has
# at most 1,048,576 rows.
LET_GO = {f"{SHEET_MAIN_NS}}}row": 1_048_576, f"{SHEET_MAIN_NS}}}si": 200_000}
# Sheets and other parts opened.
MOST_OPENED = 200
PIECE = 64 * 1024
# A tag still unfinished after this many pieces (1 MB) is not from Excel.
MOST_PIECES = 16


class TooMuchInside(Exception):
    """The file would take too much memory to read."""


class PartCheck:
    """Counts what the reader would hold of one part."""

    def __init__(self):
        self.held = self.held_text = self.text = self.quiet = 0
        self.let_go = dict.fromkeys(LET_GO, 0)
        self.outside = []  # What was held when each open row began.
        self.parser = expat.ParserCreate(namespace_separator="}")
        self.parser.ordered_attributes = True
        self.parser.StartElementHandler = self.start
        self.parser.EndElementHandler = self.end
        self.parser.CharacterDataHandler = self.letters
        self.parser.CommentHandler = self.letters
        self.parser.StartDoctypeDeclHandler = self.doctype

    def read(self, part) -> None:
        while piece := part.read(PIECE):
            self.quiet += 1
            self.parser.Parse(piece, False)
            if self.quiet > MOST_PIECES:
                raise TooMuchInside
        self.parser.Parse(b"", True)

    def start(self, name, attributes):
        self.quiet = 0
        if name in LET_GO:
            self.outside.append((self.held, self.held_text))
        self.held += 1 + len(attributes) // 2
        if self.held > MOST_HELD:
            raise TooMuchInside

    def end(self, name):
        self.quiet = 0
        if name in LET_GO:
            self.held, self.held_text = self.outside.pop()
            self.let_go[name] += 1
            if self.let_go[name] > LET_GO[name]:
                raise TooMuchInside

    def letters(self, text):
        self.quiet = 0
        self.text += len(text)
        self.held_text += len(text)
        if self.held_text > MOST_HELD_TEXT or self.text > MOST_TEXT:
            raise TooMuchInside

    def doctype(self, *_details):
        # Excel never writes one; it can make a small part grow as it is read.
        raise TooMuchInside


class CheckedArchive(zipfile.ZipFile):
    """The zip as openpyxl uses it: read() for a part it wants whole, open() for the sheets and
    their text. Checked here, so it doesn't matter what the file calls its parts."""

    def __init__(self, data: bytes):
        super().__init__(io.BytesIO(data))
        self.whole_bytes = self.opened = 0
        self.checked = set()

    def check(self, name) -> None:
        if name in self.checked:
            return
        with super().open(name) as part:
            PartCheck().read(part)
        self.checked.add(name)

    def read(self, name, pwd=None):
        self.whole_bytes += self.getinfo(name).file_size
        if self.whole_bytes > MOST_WHOLE_BYTES:
            raise TooMuchInside
        try:
            self.check(name)
        except expat.ExpatError:
            pass  # Not XML (a picture), or broken: the reader decides, as before.
        with super().open(name) as part:
            return part.read()

    def open(self, name, *args, **options):
        self.opened += 1
        if self.opened > MOST_OPENED:
            raise TooMuchInside
        self.check(name)
        return super().open(name, *args, **options)


def open_sheet_file(data: bytes):
    """The workbook, as load_workbook(read_only=True, data_only=True) gives it. Raises
    TooMuchInside, also while its rows are read."""
    reader = ExcelReader(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    reader.archive.close()
    reader.archive = CheckedArchive(data)
    reader.read()
    return reader.wb
