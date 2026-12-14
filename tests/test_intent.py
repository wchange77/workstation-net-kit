"""Native dialog dismissal must settle exactly the decision that opened it."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class IntentTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_native_dismiss_and_immediate_reopen(self):
        source = (Path(__file__).parents[1] / "ui/ward-controls.js").read_text(encoding="utf-8")
        page = """<title>pending</title><dialog id="intent"><h2 id="intent-title"></h2><dl id="intent-files"></dl>
<p id="intent-message"></p><button id="cancel-intent"></button><button id="accept-intent"></button></dialog>
<script>""" + source + """
(async()=>{
  const box=document.getElementById("intent"), ask=()=>WardControls.confirmIntent("Review","Example");
  const pending=ask(); if(ask()!==false)return;
  box.close(); if(await pending!==false)return;
  const next=ask(); box.dispatchEvent(new Event("close"));
  if(!box.open)return; document.getElementById("accept-intent").click();
  if(await next===true)document.title="PASS";
})();
</script>"""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "dialog.html"
            path.write_text(page, encoding="utf-8")
            out = subprocess.check_output([os.environ["WNK_TEST_BROWSER"], "--headless", "--no-first-run",
                "--disable-background-networking", "--disable-gpu", "--user-data-dir=" + td + "/browser",
                "--virtual-time-budget=1000", "--dump-dom", path.as_uri()], timeout=20, stderr=subprocess.DEVNULL)
            self.assertIn(b"<title>PASS</title>", out[:200])
