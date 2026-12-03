"""
Reading FYDP marks from a spreadsheet: one mark per student per course outcome.

The department runs the Final Year Design Project on another platform and, at the end,
has each student's marks per CO. This reads such a file (an export, or the template
built below) without assuming one exact layout:

- any sheet whose header row (within its first rows) has a student ID column and at
  least one CO column is read; sheets without one are skipped, so a file may hold one
  sheet per section;
- the student ID column may be called "Student ID", "ID", "Reg. No", "Roll" and so on;
- CO columns are "CO1", "CO 2", "CO-3"…, optionally with full marks: "CO1 (10)",
  "CO1 [10 marks]", "CO1 / 10", "CO1 out of 10";
- other columns (name, section, total, grade…) are kept for display or ignored;
- a mark is a number; "A", "Ab" or "Absent" marks the student absent (for the whole FYDP,
  so in every CO column); a blank cell leaves the stored mark as it is.

Nothing here touches the database: `parse_marks_file` returns what the file says, and
the import service decides what may be saved.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

MAX_ROWS = 5000
HEADER_SEARCH_ROWS = 20
_HUNDREDTH = Decimal("0.01")

_ID_HEADER = re.compile(
    r"^(student\s*s?\s*)?(id|id\s*no|no|number|reg(istration)?(\s*no)?|roll(\s*no)?)$"
)
_NAME_HEADERS = {"name", "student name", "students name", "student s name", "full name"}
_CO_HEADER = re.compile(r"^\s*co\s*[-_.]?\s*(\d+)\b(.*)$", re.IGNORECASE)
_FULL_MARKS = (
    re.compile(r"[(\[]\s*(\d+(?:\.\d+)?)\s*(?:marks?)?\s*[)\]]", re.IGNORECASE),
    re.compile(r"(?:/|out\s+of|full\s*marks?\s*:?|max(?:imum)?\s*:?)\s*(\d+(?:\.\d+)?)", re.IGNORECASE),
    re.compile(r"^\s*[-:]\s*(\d+(?:\.\d+)?)\s*(?:marks?)?\s*$", re.IGNORECASE),
)
_ABSENT = {"a", "ab", "abs", "absent"}
_BLANK = {"", "-", "–", "—"}


@dataclass
class FileColumn:
    code: str  # "CO1"
    header: str  # as written in the file
    full_marks: Decimal | None


@dataclass
class Cell:
    kind: str  # "mark" | "absent" | "blank" | "invalid"
    value: Decimal | None = None
    raw: str = ""


@dataclass
class FileRow:
    sheet: str
    row: int  # 1-based, as Excel shows it
    student_id: str  # normalized for matching
    raw_id: str
    name: str | None
    cells: dict[str, Cell]  # by CO code


@dataclass
class ParsedFile:
    columns: dict[str, FileColumn] = field(default_factory=dict)
    rows: list[FileRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    sheets_read: list[str] = field(default_factory=list)
    sheets_skipped: list[str] = field(default_factory=list)
    ignored_headers: list[str] = field(default_factory=list)


def normalize_student_id(value: object) -> str:
    """'221-15-1234 ', 22115.0 and ' 221 15 1234' compare as the same ID."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", "", str(value)).upper()


def co_code(value: str) -> str | None:
    """'CO 2', 'co-2', 'CO2' → 'CO2'."""
    match = _CO_HEADER.match(value or "")
    return f"CO{int(match.group(1))}" if match else None


def _plain(header: object) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", str(header or "").lower())
    return re.sub(r"\s+", " ", text).strip()


def _id_rank(header: object) -> int:
    """'Student ID' beats 'Reg. No' beats a bare 'No' (often a serial number)."""
    words = _plain(header).split()
    if "id" in words:
        return 3
    if any(w.startswith(("reg", "roll")) for w in words):
        return 2
    return 1


def _co_column(header: object) -> FileColumn | None:
    text = str(header or "").strip()
    match = _CO_HEADER.match(text)
    if not match:
        return None
    full_marks = None
    for pattern in _FULL_MARKS:
        found = pattern.search(match.group(2))
        if found:
            full_marks = Decimal(found.group(1))
            break
    return FileColumn(code=f"CO{int(match.group(1))}", header=text, full_marks=full_marks)


def _cell(value: object) -> Cell:
    if value is None:
        return Cell("blank")
    if isinstance(value, bool):
        return Cell("invalid", raw=str(value))
    if isinstance(value, int | float | Decimal):
        if isinstance(value, float) and value != value:  # NaN
            return Cell("blank")
        number = Decimal(str(value))
    else:
        text = str(value).strip()
        if text in _BLANK:
            return Cell("blank")
        if text.lower() in _ABSENT:
            return Cell("absent", raw=text)
        try:
            number = Decimal(text)
        except InvalidOperation:
            return Cell("invalid", raw=text)
    if not number.is_finite() or number < 0:
        return Cell("invalid", raw=str(value))
    return Cell("mark", number.quantize(_HUNDREDTH, rounding=ROUND_HALF_UP), raw=str(value))


def _sheets(data: bytes, filename: str) -> list[tuple[str, list[tuple]]]:
    if filename.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        return [("CSV", [tuple(r) for r in csv.reader(io.StringIO(text))][: MAX_ROWS + HEADER_SEARCH_ROWS])]
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheets = []
    for sheet in workbook.worksheets:
        rows = []
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if i >= MAX_ROWS + HEADER_SEARCH_ROWS:
                break
            rows.append(row)
        sheets.append((sheet.title, rows))
    workbook.close()
    return sheets


def parse_marks_file(data: bytes, filename: str) -> ParsedFile:
    parsed = ParsedFile()
    try:
        sheets = _sheets(data, filename or "")
    except Exception:
        parsed.errors.append(
            "The file could not be read. Save it as an Excel workbook (.xlsx) or a CSV file and try again."
        )
        return parsed

    for title, rows in sheets:
        header_at = None
        for i, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
            has_id = any(_ID_HEADER.match(_plain(cell)) for cell in row if cell is not None)
            has_co = any(_co_column(cell) for cell in row if cell is not None)
            if has_id and has_co:
                header_at = i
                break
        if header_at is None:
            parsed.sheets_skipped.append(title)
            continue

        header = rows[header_at]
        id_col = max(
            (i for i, cell in enumerate(header) if cell is not None and _ID_HEADER.match(_plain(cell))),
            key=lambda i: (_id_rank(header[i]), -i),
        )
        name_col = next(
            (i for i, cell in enumerate(header) if cell is not None and _plain(cell) in _NAME_HEADERS), None
        )
        co_cols: dict[int, FileColumn] = {}
        for i, cell in enumerate(header):
            column = _co_column(cell) if cell is not None else None
            if column is None:
                if cell is not None and i not in (id_col, name_col):
                    text = str(cell).strip()
                    if text and text not in parsed.ignored_headers:
                        parsed.ignored_headers.append(text)
                continue
            if any(c.code == column.code for c in co_cols.values()):
                parsed.errors.append(f'Sheet "{title}" has two columns for {column.code}.')
                continue
            known = parsed.columns.get(column.code)
            if known and known.full_marks != column.full_marks and None not in (
                known.full_marks, column.full_marks
            ):
                parsed.errors.append(
                    f"{column.code} has different full marks in different sheets "
                    f'("{known.header}" and "{column.header}").'
                )
            if known is None or (known.full_marks is None and column.full_marks is not None):
                parsed.columns[column.code] = column
            co_cols[i] = column
        parsed.sheets_read.append(title)

        for offset, row in enumerate(rows[header_at + 1:], start=header_at + 2):
            raw_id = row[id_col] if id_col < len(row) else None
            student_id = normalize_student_id(raw_id)
            if not student_id:
                continue
            if len(parsed.rows) >= MAX_ROWS:
                parsed.errors.append(f"The file has more than {MAX_ROWS} student rows.")
                return parsed
            name = row[name_col] if name_col is not None and name_col < len(row) else None
            parsed.rows.append(FileRow(
                sheet=title,
                row=offset,
                student_id=student_id,
                raw_id=str(raw_id).strip() if not isinstance(raw_id, float) else student_id,
                name=str(name).strip() if name not in (None, "") else None,
                cells={c.code: _cell(row[i] if i < len(row) else None) for i, c in co_cols.items()},
            ))

    if not parsed.sheets_read and not parsed.errors:
        parsed.errors.append(
            "No sheet has a header row with a student ID column and CO columns "
            "(for example: Student ID, CO1, CO2). Download the template to see the layout."
        )
    return parsed


# ── template ─────────────────────────────────────────────────────────────────

@dataclass
class TemplateStudent:
    student_id: str
    name: str
    section: str
    # Marks already saved, by CO code: a number, or "A" for absent.
    marks: dict[str, Decimal | str] = field(default_factory=dict)


def build_template(
    course_label: str,
    columns: list[tuple[str, Decimal | None]],
    students: list[TemplateStudent],
) -> bytes:
    """A workbook with one row per enrolled student and one column per CO."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "FYDP marks"
    header = ["Student ID", "Student Name", "Section"] + [
        f"{code} ({_marks_text(full)})" if full is not None else code for code, full in columns
    ]
    sheet.append(header)
    bold, fill = Font(bold=True), PatternFill("solid", fgColor="E8F0EC")
    for cell in sheet[1]:
        cell.font, cell.fill = bold, fill
    for student in students:
        saved = [student.marks.get(code) for code, _ in columns]
        sheet.append([student.student_id, student.name, student.section] + [
            float(v) if isinstance(v, Decimal) else v for v in saved
        ])
    widths = [16, 30, 14] + [max(10, len(h) + 2) for h in header[3:]]
    for i, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(i)].width = width
    sheet.freeze_panes = "D2"

    notes = workbook.create_sheet("How to fill")
    for line in (
        [f"FYDP marks — {course_label}"],
        [],
        ["One row per student, one column per course outcome (CO)."],
        ["Enter each student's marks for every CO, out of the full marks in the column header."],
        ["Marks already saved in Obelytics are filled in; change them here or leave them."],
        ['Write "A" in every CO column for a student who was absent. Leave a cell empty to keep the mark already saved.'],
        ["Keep the Student ID column as it is; name and section are only for reading."],
        ["Marks exported from another system work too: keep a Student ID column and CO1, CO2… columns."],
        ['If no FYDP marks are set up for the course yet, put full marks in each CO header, e.g. "CO1 (10)".'],
    ):
        notes.append(line)
    notes["A1"].font = bold
    notes.column_dimensions["A"].width = 100

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _marks_text(value: Decimal) -> str:
    return format(value.normalize(), "f")
