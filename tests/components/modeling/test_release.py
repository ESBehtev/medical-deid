import json
import tempfile
import unittest
from pathlib import Path

from modeling.release import checksums, verify


class ReleaseTests(unittest.TestCase):
    def test_detects_changed_missing_and_extra_files(self):
        for change in ("changed", "missing", "extra"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                model = root / "weights"
                model.write_bytes(b"model")
                (root / "release.json").write_text(
                    json.dumps({"files": checksums(root)})
                )
                verify(root)
                if change == "changed":
                    model.write_bytes(b"other model")
                elif change == "missing":
                    model.unlink()
                else:
                    (root / "extra").write_bytes(b"unexpected")
                with self.assertRaises(ValueError):
                    verify(root)
