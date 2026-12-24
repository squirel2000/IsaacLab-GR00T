import unittest
from pathlib import Path
from support import service

class Paths(unittest.TestCase):
    def setUp(self): self.s=service(self,"toybench",True)
    def test_parent(self):
        with self.assertRaises(ValueError): self.s._path("../other")
    def test_absolute(self):
        with self.assertRaises(ValueError): self.s._path("/etc/passwd")
    def test_symlink(self):
        (self.s.root/"escape").symlink_to("/etc")
        with self.assertRaises(ValueError): self.s._path("escape/passwd")
    def test_undeclared(self):
        with self.assertRaises(KeyError): self.s.read_document("reach_target","unknown")
    def test_declared(self): self.assertTrue(self.s.read_document("reach_target","config")["data"])
