import unittest
from pathlib import Path
import re

class Isolation(unittest.TestCase):
    def test_core(self):
        for name in "model workspace adapter proposals yamledit service http_app signoff mcp_server prompt".split():
            with self.subTest(file=name):
                self.assertIsNone(re.search("packing|isaaclab|openarm|pouch|robodojo|toybench",Path("studio",name+".py").read_text(),re.I))
    def test_web(self):
        for p in Path("web").rglob("*"):
            if p.is_file():
                self.assertIsNone(re.search("packing|isaaclab|openarm|pouch|robodojo|toybench",p.read_text(),re.I))
