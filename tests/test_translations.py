import gettext
import io
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from compile_translations import read_po, to_mo


class Translations(unittest.TestCase):
    def test_every_text_is_translated_and_none_is_left_over(self):
        used = set()
        for file in (ROOT / "extension").glob("*.js"):
            used |= set(re.findall(r"\bN?_\('([^']*)'\)", file.read_text(encoding="utf-8")))
        for file in (ROOT / "desktop").glob("*.py"):
            used |= set(re.findall(r"\b_\([\"']([^\"']*)[\"']\)", file.read_text(encoding="utf-8")))
        self.assertGreater(len(used), 40)
        for po in (ROOT / "extension/po").glob("*.po"):
            self.assertEqual(set(read_po(po.read_text(encoding="utf-8"))) - {""}, used, po.name)

    def test_placeholders_survive(self):
        for po in (ROOT / "extension/po").glob("*.po"):
            for source, text in read_po(po.read_text(encoding="utf-8")).items():
                if source:
                    self.assertEqual(re.findall(r"{\w+}", source), re.findall(r"{\w+}", text), source)

    def test_compiled_file_is_readable(self):
        mo = to_mo(read_po((ROOT / "extension/po/tr.po").read_text(encoding="utf-8")))
        turkish = gettext.GNUTranslations(io.BytesIO(mo))
        self.assertEqual(turkish.gettext("Left"), "Sol")
        self.assertEqual(turkish.gettext("unknown"), "unknown")


if __name__ == "__main__":
    unittest.main()
