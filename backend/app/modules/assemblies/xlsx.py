"""BOM import from an Excel workbook (first sheet, header row, then one row per BOM line)."""

import io
import zipfile
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from pydantic import ValidationError

from app.core.errors import AppError
from app.modules.assemblies.schemas import BomItemIn
from engines.bom.assembly_cost import MAX_CHILD_PARTS

COLUMNS = ("ref", "parent_ref", "part_name", "part_number", "quantity", "unit_cost", "cost_note")
REQUIRED = ("ref", "part_name", "quantity")
MAX_FILE_BYTES = 1024 * 1024
MAX_UNZIPPED_BYTES = 10 * 1024 * 1024


def _error(message: str, problems: list[str] | None = None) -> AppError:
    return AppError(message, code="IMPORT_FAILED", status_code=422, details={"problems": problems or [message]})


def template_workbook() -> bytes:
    book = Workbook()
    book.active.title = "BOM"
    book.active.append(list(COLUMNS))
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # Excel stores "1" typed as a number as 1.0
    return str(value).strip()


def parse_bom(content: bytes) -> list[BomItemIn]:
    """All-or-nothing: any bad row rejects the file and every problem is reported with its row number."""
    if len(content) > MAX_FILE_BYTES:
        raise _error("The file is larger than 1 MB")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise _error("The workbook is too large when unpacked")
        sheet = load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
        rows = []
        for row in sheet.iter_rows(values_only=True, max_col=20):
            rows.append(row)
            if len(rows) > MAX_CHILD_PARTS + 200:
                raise _error(f"A BOM can have at most {MAX_CHILD_PARTS} rows")
    except AppError:
        raise
    except Exception as exc:  # openpyxl raises many unrelated types for damaged input
        raise _error("This is not a readable .xlsx file") from exc

    if not rows:
        raise _error("The first sheet is empty")
    header = [_text(c).lower() for c in rows[0]]
    absent = [c for c in REQUIRED if c not in header]
    if absent:
        raise _error(f"Missing column(s): {', '.join(absent)}")

    items, problems = [], []
    for number, row in enumerate(rows[1:], start=2):
        record = {c: _text(row[header.index(c)]) if c in header and header.index(c) < len(row) else "" for c in COLUMNS}
        if not any(record.values()):
            continue
        try:
            quantity = Decimal(record["quantity"])
            if quantity != int(quantity):
                raise ValueError("quantity must be a whole number")
            items.append(
                BomItemIn(
                    key=record["ref"],
                    parent_key=record["parent_ref"] or None,
                    part_name=record["part_name"],
                    part_number=record["part_number"],
                    quantity=int(quantity),
                    # Excel numbers arrive as binary floats: str() gives the shortest form, e.g. 12.1
                    known_unit_cost=Decimal(record["unit_cost"]) if record["unit_cost"] else None,
                    cost_note=record["cost_note"],
                )
            )
        except ValidationError as exc:
            problems += [f"Row {number}: {'.'.join(map(str, e['loc']))} {e['msg']}" for e in exc.errors()]
        except (InvalidOperation, ValueError, OverflowError):
            problems.append(f"Row {number}: quantity must be a whole number and unit_cost a number")
    if problems:
        raise _error(f"{len(problems)} problem(s) in the workbook", problems)
    if not items:
        raise _error("The workbook has no BOM rows")
    if len(items) > MAX_CHILD_PARTS:
        raise _error(f"A BOM can have at most {MAX_CHILD_PARTS} rows (got {len(items)})")
    return items
