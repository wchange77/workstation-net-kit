"""Only the reviewed original model is part of the distribution. No private model lookup."""
import hashlib
import json
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from preview_actor import build

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "ui/rowan.k2d"
DIGEST = "f5c1758380c7ec7050c5ebc1f79c6d03d758cbd06af553b254e27a2326f2e102"


class RowanTests(unittest.TestCase):
    def test_only_original_audited_bundle_and_complete_textures(self):
        self.assertFalse(MODEL.is_symlink())
        raw = MODEL.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), DIGEST)
        magic, size = struct.unpack_from("<4sI", raw)
        self.assertEqual(magic, b"K2D1")
        header = raw[8:8+size].decode()
        self.assertNotRegex(header.lower(), r"https?:|/home/|/tmp/|/users/|[a-z]:\\")
        model = json.loads(header)
        self.assertEqual((model["name"], model["size"], model["head3dMode"]), ("rowan", [2048, 2048], "true3d"))
        self.assertEqual(len(model["layers"]), 27)
        self.assertEqual(len(model["p2lMouth"]["meshes"]), 4)
        # Do not let the portrait silently regress to a centered, front-facing rig.
        mouth = model["curves"]["mouth"]
        self.assertLess((mouth["xa"]+mouth["xb"])/2, model["size"][0]*.45)
        face = model["curves"]["face"]
        self.assertLess(max(face["RL"]), .75 * max(face["RR"]))
        self.assertLess(face["cx"], model["view"]["cx"]-100)
        self.assertIn("頭飾", model["rigidPins"])
        offset = 8 + size
        for layer in model["layers"]:
            self.assertEqual(offset, 8 + size + layer["off"])
            self.assertEqual(raw[offset:offset+4], b"RIFF")
            self.assertEqual(raw[offset+8:offset+12], b"WEBP")
            self.assertEqual(struct.unpack_from("<I", raw, offset+4)[0]+8, layer["len"])
            if layer["name"] == "頭飾":
                self.assertEqual(raw[offset:offset+layer["len"]], (ROOT / "ui/rowan-pin.webp").read_bytes())
            offset += layer["len"]
        self.assertEqual(offset, len(raw))
        coast = ROOT / "ui/coast.webp"
        self.assertFalse(coast.is_symlink())
        atlas = coast.read_bytes()
        self.assertEqual(atlas[8:16], b"WEBPVP8 ")
        self.assertEqual(struct.unpack_from("<HH", atlas, 26), (1536, 1024))
        self.assertEqual(hashlib.sha256(atlas).hexdigest(),
                         "d43c4d27b4cb83366e04c3a1e89a1cc86c466e5039fbc3d7d964ec9ad6ffdf66")

    def test_every_forge_layer_gate_passed(self):
        receipt = json.loads((ROOT / "assets/rowan-integrity.json").read_bytes())["rowan"]
        self.assertIs(receipt.pop("ok"), True)
        self.assertEqual(len(receipt), 28)
        for gate, finding in receipt.items():
            self.assertIs(finding["ok"], True, gate)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_proof_pin_does_not_steal_pointer_release(self):
        script = """
<script>
const ready=setInterval(()=>{
  if(document.documentElement.dataset.pilot!=="on")return;
  clearInterval(ready);
  const b=document.querySelector("nav button"), r=b.getBoundingClientRect();
  const clientX=r.left+6,clientY=r.top+8;
  b.dispatchEvent(new PointerEvent("pointerdown",{bubbles:true,button:0,isPrimary:true,clientX,clientY}));
  const pin=document.querySelector(".pin-spark");
  document.title=pin && pin.offsetWidth===24 && document.elementFromPoint(clientX,clientY)===b?"PASS":"intercepted";
},4);
</script>"""
        with tempfile.TemporaryDirectory() as td:
            page = Path(td) / "index.html"
            page.write_text(build().replace("</html>", script + "</html>"), encoding="utf-8")
            result = subprocess.run([os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-gpu",
                                     "--disable-extensions", "--disable-background-networking", "--no-first-run",
                                     "--user-data-dir=" + td + "/profile", "--window-size=640,740", "--dump-dom",
                                     "--virtual-time-budget=20000", page.as_uri()],
                                    capture_output=True, timeout=25, check=True)
            self.assertEqual(result.stdout.decode().split("<title>")[1].split("</title>")[0], "PASS")
