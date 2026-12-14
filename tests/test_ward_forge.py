"""Optional local Forge comparison. Only the original drawing is used in tests."""
from base64 import b64decode
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from preview_forge import MODULES, build_forge, player_source


class ForgePreviewTest(unittest.TestCase):
    @unittest.skipUnless(os.getenv("WNK_TEST_BROWSER") and os.getenv("WNK_FORGE_RUNTIME"),
                         "requires Chromium and the separately pinned Forge player")
    def test_no_webgpu_shows_real_layers_instead_of_animated_claim(self):
        pixel = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/aX8AAAAASUVORK5CYII=")
        header = json.dumps({
            "name": "test", "size": [2, 2],
            "curves": {key: {} for key in ("face", "eyeL", "eyeR", "mouth")},
            "layers": [{"w": 1, "h": 1, "len": len(pixel), "off": i*len(pixel), "mime": "image/png",
                        "name": f"front-{i}", "path": "頭/前髪"} for i in range(31)],
        }).encode()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            model = root / "synthetic.k2d"
            model.write_bytes(b"K2D1" + len(header).to_bytes(4, "little") + header + pixel*31)
            page = build_forge(Path(os.environ["WNK_FORGE_RUNTIME"]), model)
            page = page.replace("<body>", """<body><script>
Object.defineProperty(navigator,"gpu",{value:undefined});
</script>""")
            check = """<script>
setTimeout(async()=>{
  const el=id=>document.getElementById(id);
  const ok=(test,msg)=>{if(!test)throw Error(msg)};
  try {
    ok(document.body.dataset.view==="parts" && el("rig").disabled,"no graphics fallback");
    const list=el("layer-list");
    ok(list.children.length===31,"missing textures");
    ok(el("facts").textContent.includes("31 层"),"not the manifest count");
    ok([...list.children].every(b=>b.scrollHeight<=b.clientHeight+1),"texture grid overlaps");
    ok(list.scrollHeight>list.clientHeight && document.documentElement.scrollWidth<=innerWidth,"scrolling");
    ok(!el("status").textContent.includes("WebGPU"),"false renderer");
    const file=el("file");
    const invalid={name:"invalid.k2d",size:11,arrayBuffer:async()=>new Uint8Array(11).buffer};
    Object.defineProperty(file,"files",{value:[invalid]});
    file.dispatchEvent(new Event("change"));
    await Promise.resolve();
    ok(!file.disabled && !el("notice").hidden && list.children.length===31,"invalid selection replaced current");
    document.body.dataset.test="PASS offline fallback";
  }catch(e){document.body.dataset.test="FAIL "+e.message;}
},420);
</script>"""
            target=root/"sample.html"
            target.write_text(page.replace("</body>",check+"</body>"),encoding="utf8")
            result = subprocess.run([os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-gpu",
                "--disable-background-networking", "--no-first-run", "--disable-sync", "--disable-extensions",
                "--window-size=390,844", f"--user-data-dir={root}/test", "--virtual-time-budget=2000",
                "--dump-dom", target.as_uri()], capture_output=True, check=True, timeout=35)
            body = result.stdout.decode().split("<body",1)[1].split(">",1)[0]
            self.assertIn('data-test="PASS offline fallback"',body)

    def test_unverified_player_cannot_run_or_modify_the_widget(self):
        with tempfile.TemporaryDirectory() as td:
            for name in MODULES:
                (Path(td) / name).write_text("throw Error('unexpected script')", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "revision"):
                player_source(Path(td))

    @unittest.skipUnless(os.getenv("WNK_FORGE_RUNTIME"), "point WNK_FORGE_RUNTIME at the pinned Ubuntu ui/k2d")
    def test_standalone_forge_packaging(self):
        runtime = Path(os.environ["WNK_FORGE_RUNTIME"])
        html = build_forge(runtime)
        self.assertIn("Copyright (c) 2026 Peng Xiao", html)
        self.assertIn("class K2DStagePlayer", html)
        self.assertIn("connect-src 'none'", html)
        self.assertIn('sandbox="allow-scripts"', html)
        self.assertNotIn("allow-same-origin", html)
        self.assertNotIn("<!--PLAYER-->", html)
        for slot in ("model", "still"):
            self.assertIn(f'<script id="{slot}" type="application/octet-stream"></script>', html)
        self.assertNotIn(str(runtime), html)
        self.assertNotIn("import { createK2DEngine }", html)
        self.assertNotIn('src="/', html)
        self.assertNotIn("://127.0.0.1:", html)
        with self.assertRaisesRegex(ValueError, "poster box"):
            build_forge(runtime, poster_box=(1, 2, 3, 4))
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "not-a-model.k2d"
            fake.write_bytes(b"wrong format")
            with self.assertRaises(ValueError):
                build_forge(runtime, fake)
            fake.write_bytes(b"K2D1\xff\xff\xff\xff")
            with self.assertRaises(ValueError):
                build_forge(runtime, fake)


if __name__=="__main__":
    unittest.main()
