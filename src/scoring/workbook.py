"""Write one run as an Excel workbook, for reading and analysis.

Sheets: ranking (one row per model), answers, judgements, labels, scores, and
run (the run's settings). The working log stays a CSV file (exports/raw/), which
a run appends to as it goes; this workbook is rewritten from it at the end.
"""

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from src.scoring.report import RANKING_COLUMNS
from src.scoring.schema import LEVELS
from src.scoring.store import COLUMNS, LogStore

# Log kind -> sheet name.
SHEETS = {"answer": "answers", "judgement": "judgements", "label": "labels", "score": "scores"}
# Clearer headers for the `text` column, by kind.
TEXT_HEADER = {"answer": "answer", "judgement": "reason"}
# Columns that hold long text: wrapped and wide.
LONG = {"answer", "reason", "error", "call_settings"}
# Excel's limit is 32,767 characters per cell.
MAX_CELL = 32_000
# Shown first in the ranking sheet; label shares and category scores follow as columns.
RANKING_FIRST = ("rank", "model_name", "provider", "effort", "overall_score", "level", "label", "evaluation", "issues")


def _cell(value):
    """A value Excel can hold: text for times, lists and objects; no control characters; not too long."""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
        if len(value) > MAX_CELL:
            value = value[:MAX_CELL] + " …[cut: too long for Excel]"
    return value


def _add_sheet(book: Workbook, title: str, header: list[str], rows: list[list]) -> None:
    sheet = book.create_sheet(title)
    sheet.append(header)
    for row in rows:
        sheet.append([_cell(value) for value in row])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    if rows:
        sheet.auto_filter.ref = sheet.dimensions
    for index, name in enumerate(header, start=1):
        letter = get_column_letter(index)
        if name in LONG:
            sheet.column_dimensions[letter].width = 80
            for cell in sheet[letter][1:]:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        else:
            longest = max([len(str(name))] + [len(str(_cell(r[index - 1]) or "")) for r in rows[:200]])
            sheet.column_dimensions[letter].width = min(max(longest + 2, 8), 40)


def _ranking_sheet(book: Workbook, rankings: list[dict]) -> None:
    if not rankings:
        _add_sheet(book, "ranking", ["note"], [["No ranking was written for this run, e.g. because calls failed."]])
        return
    categories = sorted({key for row in rankings for key in row["category_scores"]})
    rest = [c for c in RANKING_COLUMNS if c not in RANKING_FIRST and c not in ("category_scores", "label_shares")]
    header = [*RANKING_FIRST, *(f"share: {level}" for level in LEVELS), *(f"category: {c}" for c in categories), *rest]
    rows = [
        [json.dumps(row[c]) if c == "issues" else row[c] for c in RANKING_FIRST]
        + [row["label_shares"].get(level) for level in LEVELS]
        + [row["category_scores"].get(c) for c in categories]
        + [row[c] for c in rest]
        for row in rankings
    ]
    _add_sheet(book, "ranking", header, rows)


def _kind_sheet(book: Workbook, kind: str, rows: list[dict]) -> None:
    """One sheet for one kind of log row: the columns it uses, then its details as columns."""
    columns = [c for c in COLUMNS if c != "kind" and any(row[c] not in (None, "") for row in rows)]
    details = sorted({key for row in rows for key in row["details"]})
    header = [TEXT_HEADER.get(kind, c) if c == "text" else c for c in columns] + details
    _add_sheet(book, SHEETS[kind], header, [[row[c] for c in columns] + [row["details"].get(k) for k in details] for row in rows])


def write_workbook(store: LogStore, run_id: int, path: Path) -> Path:
    """Write the run's ranking and log to an .xlsx file and return its path."""
    rows = store.log.read(run_id)
    book = Workbook()
    book.remove(book.active)
    _ranking_sheet(book, store.log.rankings(run_id))
    for kind in SHEETS:
        _kind_sheet(book, kind, [row for row in rows if row["kind"] == kind])
    settings = next((row["details"] for row in rows if row["kind"] == "run"), {})
    _add_sheet(book, "run", ["setting", "value"], [[key, value] for key, value in settings.items()])
    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path
