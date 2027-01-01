"""What init writes in Notion is told apart by its icons: Notion's own, in purple."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class TestIcons(unittest.TestCase):
    def test_every_view_of_entities_has_an_icon(self):
        calls = read("skills/init/references/notion-calls.md")
        views = calls.split("### 1.6 ")[1].split("## 2. ")[0]
        configures = re.findall(r'"configure": "(.*)"}', views)
        self.assertEqual(len(configures), 3)
        for configure in configures:
            self.assertRegex(configure, r'ICON \\"icons/(grid|target|<ICON>)_purple\\"')
        rows = [line.split("|") for line in views.splitlines() if line.startswith("| ")][1:]
        types = [row[2].strip(" `") for row in rows]
        for kind in ("organization", "person", "mission", "project", "finance",
                     "real_estate", "admin", "health", "deal", "repository"):
            self.assertIn(kind, types)
        icons = [row[3].strip(" `") for row in rows]
        self.assertEqual(len(set(icons)), len(rows), "one icon for each type")

    def test_the_pages_are_made_with_their_icon(self):
        for path, icon in (
            ("skills/init/references/workspace.md", "brain"),
            ("skills/init/references/notion-calls.md", "bookmark"),
            ("pages/README.md", "directional-sign"),
        ):
            self.assertRegex(read(path), rf'(?:"icon": "|ICON \\")icons/{icon}_purple', path)

    def test_every_icon_is_purple(self):
        for path in ("skills/init/references/workspace.md",
                     "skills/init/references/notion-calls.md", "pages/README.md"):
            for name in re.findall(r"icons/[^\"\\ `]+", read(path)):
                self.assertTrue(name.endswith("_purple"), f"{path}: {name}")


if __name__ == "__main__":
    unittest.main()
