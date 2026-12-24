import re
import unittest
from studio.lifecycle import SKILL_STAGES
from studio.workspace import Workspace

class Lifecycle(unittest.TestCase):
    def test_titles(self):
        text=(Workspace().resolve("skillkit")/"references/lifecycle.md").read_text()
        self.assertEqual(re.findall(r"^## (S\d) (.+)$",text,re.M),[(s.id,s.title) for s in SKILL_STAGES])
