# Tests for John's office lines: every line fills in, none says a time, and each is said once before any comes again
import re
import unittest
from nestor import office_lines
from nestor import office
KINDS = [office_lines.NEEDS, office_lines.DONE, office_lines.WORKING, office_lines.FINISHED, office_lines.QUIET,
         office_lines.QUIET_AFTER, office_lines.LAMP, office_lines.NOBODY]
TITLES = ("sir", "boss", "chief", "pal", "ace", "partner", "friend", "Mister K")

# The lines John says about Claude
class OfficeLinesTests(unittest.TestCase):
    # Every line fills in with just the project, and none says a time
    def test_lines_fill_in_without_a_time(self):
        # Each kind and each line
        for lines in KINDS:
            for line in lines:
                self.assertNotIn("{time}", line)
                self.assertNotIn("{", line.format(project="Nestor"))

    # No comma before his name for you, so it's said in one breath
    def test_no_comma_before_a_title(self):
        # Each kind and each line
        for lines in KINDS:
            for line in lines:
                self.assertIsNone(re.search(r",\s*(" + "|".join(TITLES) + r")\b", line), line)

    # A whole round says every line once before any comes back
    def test_each_line_once_per_round(self):
        office_lines.lines_left.clear()
        said = [office_lines.news_line("needs", "X") for _ in office_lines.NEEDS]
        self.assertEqual(sorted(said), sorted(line.format(project="X") for line in office_lines.NEEDS))

    # A tap on John or a tab still gets a line, with no time in it
    def test_tap_lines(self):
        office.clear()
        self.addCleanup(office.clear)
        office.set_session("a", "Nestor", "working")
        self.assertIn("Nestor", office.tap_line("john"))
        office.set_session("a", "Nestor", "done")
        self.assertIn("Nestor", office.tap_line("tab", "a"))
        office.set_session("a", "Nestor", "gone")
        self.assertIn("Nestor", office.tap_line("john"))

if __name__ == "__main__":
    unittest.main()
