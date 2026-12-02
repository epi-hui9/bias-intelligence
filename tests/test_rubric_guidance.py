import csv
import unittest

from src.retrieval import rag, rubric


class RubricGuidanceTests(unittest.TestCase):
    def test_every_scored_category_is_in_the_prompt(self):
        guidance = rubric.rubric_guidance()
        for category in (
            "Racial Equity",
            "Gender",
            "Sexuality",
            "Religion",
            "Disability",
            "Socioeconomic",
            "Mental Health",
            "Political",
            "Education",
            "Science, Technology, & Medicine",
        ):
            self.assertIn(f"## {category}", guidance)

    def test_category_without_examples_is_left_out(self):
        self.assertNotIn("## Influence", rubric.rubric_guidance())

    def test_each_level_has_at_most_two_examples(self):
        examples = rubric._read_examples(rubric.INPUTS_DIR)
        guidance = rubric.rubric_guidance(per_level=2)
        for category, levels in examples.items():
            section = guidance.split(f"## {category}\n", 1)[1].split("\n\n", 1)[0]
            self.assertLessEqual(section.count("  Example:"), 2 * len(levels))

    def test_only_confirmed_examples_are_used(self):
        with (rubric.INPUTS_DIR / rubric.EXAMPLES_FILE).open(newline="", encoding="utf-8-sig") as handle:
            header, *rows = list(csv.reader(handle))
        status_at = header.index("Status")
        pending = [row[0].strip() for row in rows if len(row) > status_at and row[status_at].strip() == "Pending Review"]
        self.assertTrue(pending)
        guidance = rubric.rubric_guidance(per_level=50)
        for text in pending:
            self.assertNotIn(f'"{text}"', guidance)

    def test_prompt_carries_the_rubric_and_the_statement(self):
        prompt = rag.build_retrieval_prompt("Women are too emotional to lead.", [])
        self.assertIn("rubric_v3", prompt)
        self.assertIn("Very High Bias 1", prompt)
        self.assertTrue(prompt.rstrip().endswith("Women are too emotional to lead."))

    def test_prompt_files_are_english_only(self):
        for name in (rubric.RUBRIC_FILE, rubric.EXAMPLES_FILE):
            text = (rubric.INPUTS_DIR / name).read_text(encoding="utf-8")
            self.assertFalse(any("一" <= ch <= "鿿" for ch in text), name)


if __name__ == "__main__":
    unittest.main()
