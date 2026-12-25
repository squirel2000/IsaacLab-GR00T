import tempfile
import unittest
from pathlib import Path

from hdmi_env.assets.draw import Drawing
from hdmi_env.assets.library import isaac_object


class LibraryTest(unittest.TestCase):
    def test_object_without_its_pictures_is_refused_and_a_moved_folder_is_fine(self):
        with tempfile.TemporaryDirectory() as folder:
            first, moved = Path(folder) / "first", Path(folder) / "moved"
            first.mkdir()
            (first / "wood.png").write_bytes(b"picture")
            Drawing(first / "box.usd", {"wood": dict(diffuse="./wood.png")}, 1.0).save()
            first.rename(moved)
            self.assertEqual(isaac_object("any/box.usd", moved), moved / "box.usd")
            (moved / "wood.png").unlink()
            with self.assertRaises(FileNotFoundError):
                isaac_object("any/box.usd", moved)


if __name__ == "__main__":
    unittest.main()
