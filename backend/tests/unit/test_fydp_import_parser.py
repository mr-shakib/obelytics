"""Reading FYDP marks files: tolerant headers, several sheets, absent and blank cells."""
import io
from decimal import Decimal

from openpyxl import Workbook, load_workbook

from app.modules.assessment.fydp_import import (
    TemplateStudent,
    build_template,
    co_code,
    normalize_student_id,
    parse_marks_file,
)


def _xlsx(*sheets: tuple[str, list[list]]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in sheets:
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_codes_and_ids_normalize():
    assert [co_code(h) for h in ("CO1", "co 2", "CO-3", "CO_04 (10)", "COURSE", "PO1")] == [
        "CO1", "CO2", "CO3", "CO4", None, None,
    ]
    assert normalize_student_id(" 221-15-1234 ") == "221-15-1234"
    assert normalize_student_id(2211512.0) == "2211512"
    assert normalize_student_id("ab 12") == "AB12"


def test_headers_full_marks_and_cells():
    data = _xlsx(("Marks", [
        ["FYDP final marks, Fall 2026"],  # a title row above the header
        [],
        ["Reg. No", "Student Name", "co 1 (10)", "CO-2 / 5", "CO3 out of 20", "CO4", "Total"],
        ["221-15-0001", "First Student", 7, "A", None, "8.5", 30],
        ["221-15-0002", "Second Student", 10.004, "ab", "-", "x", 25],
        [None, "a note with no ID is ignored"],
    ]))
    parsed = parse_marks_file(data, "marks.xlsx")
    assert parsed.errors == []
    assert parsed.sheets_read == ["Marks"]
    assert {c.code: c.full_marks for c in parsed.columns.values()} == {
        "CO1": Decimal("10"), "CO2": Decimal("5"), "CO3": Decimal("20"), "CO4": None,
    }
    assert parsed.ignored_headers == ["Total"]
    first, second = parsed.rows
    assert (first.student_id, first.name, first.row) == ("221-15-0001", "First Student", 4)
    assert {code: (c.kind, c.value) for code, c in first.cells.items()} == {
        "CO1": ("mark", Decimal("7.00")), "CO2": ("absent", None),
        "CO3": ("blank", None), "CO4": ("mark", Decimal("8.50")),
    }
    assert [c.kind for c in second.cells.values()] == ["mark", "absent", "blank", "invalid"]
    assert second.cells["CO1"].value == Decimal("10.00")


def test_sheets_without_a_header_are_skipped_and_ids_may_be_numbers():
    data = _xlsx(
        ("Notes", [["Read me first"], ["Marks are on the next sheets"]]),
        ("Section A", [["ID", "CO1 (10)", "CO2 (10)"], [2211510001, 5, 6]]),
        ("Section B", [["Student ID", "CO2 (10)", "CO1 (10)"], ["2211510002", 7, 8]]),
    )
    parsed = parse_marks_file(data, "marks.xlsx")
    assert parsed.errors == []
    assert parsed.sheets_read == ["Section A", "Section B"]
    assert parsed.sheets_skipped == ["Notes"]
    assert [(r.sheet, r.student_id, r.cells["CO1"].value) for r in parsed.rows] == [
        ("Section A", "2211510001", Decimal("5.00")),
        ("Section B", "2211510002", Decimal("8.00")),
    ]


def test_a_serial_number_column_is_not_taken_for_the_id():
    parsed = parse_marks_file(_xlsx(("S", [
        ["No", "Roll", "Student ID", "CO1"], [1, "r-9", "221-15-0009", 4],
    ])), "f.xlsx")
    assert [r.student_id for r in parsed.rows] == ["221-15-0009"]
    assert parsed.ignored_headers == ["No", "Roll"]


def test_layout_problems_are_reported():
    duplicate = parse_marks_file(_xlsx(("S", [["ID", "CO1", "CO 1"], ["1", 2, 3]])), "f.xlsx")
    assert duplicate.errors == ['Sheet "S" has two columns for CO1.']

    differing = parse_marks_file(_xlsx(
        ("A", [["ID", "CO1 (10)"], ["1", 2]]), ("B", [["ID", "CO1 (20)"], ["2", 3]]),
    ), "f.xlsx")
    assert len(differing.errors) == 1 and "different full marks" in differing.errors[0]

    no_header = parse_marks_file(_xlsx(("S", [["Name", "Marks"], ["x", 1]])), "f.xlsx")
    assert no_header.sheets_read == [] and "No sheet has a header row" in no_header.errors[0]

    unreadable = parse_marks_file(b"not a spreadsheet", "f.xlsx")
    assert "could not be read" in unreadable.errors[0]


def test_csv_with_a_byte_order_mark():
    data = "﻿Student ID,Name,CO1 [10 marks],CO2\n221-1,One,9,A\n".encode()
    parsed = parse_marks_file(data, "marks.CSV")
    assert parsed.errors == [] and parsed.sheets_read == ["CSV"]
    assert parsed.columns["CO1"].full_marks == Decimal("10")
    (row,) = parsed.rows
    assert (row.student_id, row.name, row.cells["CO1"].value, row.cells["CO2"].kind) == (
        "221-1", "One", Decimal("9.00"), "absent",
    )


def test_the_template_reads_back():
    data = build_template(
        "FYDP499 Final Year Design Project, Fall 2026",
        [("CO1", Decimal("10")), ("CO2", Decimal("7.5")), ("CO3", None)],
        [
            TemplateStudent("221-1", "One", "A", marks={"CO1": Decimal("8.5"), "CO2": "A"}),
            TemplateStudent("221-2", "Two", "B"),
        ],
    )
    workbook = load_workbook(io.BytesIO(data))
    assert workbook.sheetnames == ["FYDP marks", "How to fill"]
    assert [c.value for c in workbook["FYDP marks"][1]] == [
        "Student ID", "Student Name", "Section", "CO1 (10)", "CO2 (7.5)", "CO3",
    ]

    parsed = parse_marks_file(data, "template.xlsx")
    assert parsed.errors == [] and parsed.sheets_skipped == ["How to fill"]
    assert parsed.ignored_headers == ["Section"]
    assert {c.code: c.full_marks for c in parsed.columns.values()} == {
        "CO1": Decimal("10"), "CO2": Decimal("7.5"), "CO3": None,
    }
    one, two = parsed.rows
    assert (one.cells["CO1"].value, one.cells["CO2"].kind, one.cells["CO3"].kind) == (
        Decimal("8.50"), "absent", "blank",
    )
    assert all(c.kind == "blank" for c in two.cells.values())
