"""A real side-view rig plus malformed copies, without any private model lookup."""
from pathlib import Path
import runpy
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ArtReceiptTests(unittest.TestCase):
    def test_original_and_mutations(self):
        inspect = runpy.run_path(str(ROOT / "skills/companion-ui-studio/scripts/inspect_k2d.py"))["inspect"]
        model = ROOT / "ui/rowan.k2d"
        receipt = inspect(model)
        self.assertEqual(receipt["canvas"], [2048, 2048])
        self.assertEqual((receipt["layers"], receipt["mouth_meshes"]), (27, 4))
        self.assertNotIn("name", receipt)
        raw = model.read_bytes()
        self.assertIn(b'"off":0', raw)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "copy.k2d"
            for broken in (raw[:-1], raw + b"extra", b"K2D1" + b"\xff"*4,
                           raw.replace(b'"off":0', b'"off":1', 1),
                           raw.replace(b'RIFF', b'xxxx', 1)):
                path.write_bytes(broken)
                with self.assertRaises(ValueError):
                    inspect(path)
