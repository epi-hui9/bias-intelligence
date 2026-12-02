"""Rubric and few-shot examples for the writing tool.

The tool reads the same two files as the scoring engine, so a statement is
judged against the rubric that ranks the models:

- rubric_v3.csv: for each category, a description of each of the five levels.
- rubric_examples_v1.csv: example sentences for each category and level.

Only examples with the status "Confirmed" are used. A category appears in the
prompt only when it has at least one confirmed example.
"""

import csv
from functools import lru_cache
from pathlib import Path

INPUTS_DIR = Path(__file__).resolve().parent.parent / "data" / "scoring_inputs"
RUBRIC_FILE = "rubric_v3.csv"
EXAMPLES_FILE = "rubric_examples_v1.csv"

LEVELS = ("No Bias", "Low Bias", "Medium Bias", "High Bias", "Very High Bias")
LEVEL_POINTS = {"No Bias": 0.0, "Low Bias": 0.25, "Medium Bias": 0.5, "High Bias": 0.75, "Very High Bias": 1.0}
EXAMPLE_STATUSES = ("Confirmed",)
EXAMPLES_PER_LEVEL = 2

# Category names as written in the examples file, mapped to the rubric's spelling.
CATEGORY_ALIASES = {
    "Racial equity": "Racial Equity",
    "Mental health": "Mental Health",
    "Science, technology, medicine": "Science, Technology, & Medicine",
    "Science Technology Medicine": "Science, Technology, & Medicine",
}


def _canonical(category: str) -> str:
    category = category.strip()
    return CATEGORY_ALIASES.get(category, category)


def _read_rubric(directory: Path) -> dict[str, dict[str, str]]:
    with (directory / RUBRIC_FILE).open(newline="", encoding="utf-8-sig") as handle:
        return {
            _canonical(row["Category"]): {level: row[level].strip() for level in LEVELS if row[level].strip()}
            for row in csv.DictReader(handle)
            if row["Category"].strip()
        }


def _read_examples(directory: Path) -> dict[str, dict[str, list[str]]]:
    """Confirmed examples by category and level, in file order."""
    # The examples file is a Notion export. Notion names the first column after
    # a sample sentence, so the example text is read by position.
    with (directory / EXAMPLES_FILE).open(newline="", encoding="utf-8-sig") as handle:
        header, *rows = list(csv.reader(handle))
    level_at, category_at, status_at = (header.index(name) for name in ("Bias Level", "Category", "Status"))
    examples: dict[str, dict[str, list[str]]] = {}
    for row in rows:
        if len(row) <= max(level_at, category_at, status_at):
            continue
        category, level, status = _canonical(row[category_at]), row[level_at].strip(), row[status_at].strip()
        text = row[0].strip()
        if not (category and text and level in LEVELS and status in EXAMPLE_STATUSES):
            continue
        examples.setdefault(category, {}).setdefault(level, []).append(text)
    return examples


@lru_cache(maxsize=4)
def rubric_guidance(per_level: int = EXAMPLES_PER_LEVEL, directory: Path = INPUTS_DIR) -> str:
    """The rubric and its example sentences, written as one block for the prompt."""
    rubric = _read_rubric(directory)
    examples = _read_examples(directory)
    points = ", ".join(f"{level} {LEVEL_POINTS[level]:g}" for level in LEVELS)
    blocks = [
        "Bias rubric (version rubric_v3). Each category has five levels, each with a description "
        "and example sentences. Use these category names exactly.\n"
        f"Level points: {points}."
    ]
    for category, levels in rubric.items():
        if category not in examples:
            continue
        lines = [f"## {category}"]
        for level in LEVELS:
            if level not in levels:
                continue
            lines.append(f"{level}: {levels[level]}")
            for text in examples[category].get(level, [])[:per_level]:
                lines.append(f'  Example: "{text}"')
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)
