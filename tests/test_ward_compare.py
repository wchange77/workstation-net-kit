"""The comparison site is a separate artifact; exercise its real isolated frames."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from preview_widget import build, build_comparison

CHECKS = r"""
(async () => {
  const get = id => document.getElementById(id);
  const frames = () => [...document.querySelectorAll('#board iframe')];
  const select = (id, value) => {
    get(id).value = value;
    get(id).dispatchEvent(new Event('change'));
  };
  const check = (ok, label) => { if (!ok) throw Error(label); };
  const wait = async (fn, label) => {
    for(let i=0; i<120; i++) {
      if (fn()) return;
      await new Promise(resolve=>setTimeout(resolve,25));
    }
    throw Error(label);
  };
  const synced = (n, verdict) => wait(()=>frames().length === n &&
    frames().every(f=>f.dataset.verdict === verdict), n + ' / ' + verdict);
  try {
    await synced(4, 'local');
    if (localStorage.getItem('wnk-choice-v2')) {
      check(document.querySelectorAll('.selected').length===4,'restore all four');
      check(frames()[0].dataset.look==='route paper cat','restore custom A even when D was last');
      get('saved').click();
      check(get('decision').open && get('copytext').value.includes('WNK / '),'restored choice');
      check(get('saved-tabs').children.length===4,'one saved record per card');
      get('saved-tabs').children[0].click();
      check(get('copytext').value.includes('route / paper / cat'),'review custom A');
      document.title='PASS restored';
      return;
    }
    check(new Set(frames().map(f=>f.dataset.look)).size===4, 'distinct appearances');
    check(get('greet-all') && get('gallery-motion'),'missing synchronized motion');
    get('gallery-motion').click();
    await wait(()=>frames().every(f=>f.dataset.paused==="true"),"all windows paused");
    get('gallery-motion').click();
    await wait(()=>frames().every(f=>f.dataset.paused==="false"),"resume without changing looks");
    get("greet-all").click();
    await wait(()=>frames()[0].dataset.greeting==="true","greeting");
    check(frames().every(f=>f.dataset.verdict==="local"),"greeting changed state");
    check(document.querySelector('.lock').getClientRects().length>0,'simulation label missing');
    check(frames()[0].dataset.look==='route paper cat','adjust first');
    check(frames()[2].dataset.look==='ledger paper none','other frame unaffected');
    check(frames().every(f=>f.sandbox.value==='allow-scripts' && !f.contentDocument), 'isolated');
    check(document.documentElement.scrollWidth<=innerWidth+1, 'page overflow');
    const cards=()=>[...get('board').children];
    const order=()=>cards().map(card=>card.dataset.id).join('');
    const grip=cards()[0].querySelector('button.letter');
    check(grip && grip.getAttribute('aria-label'),'accessible move grip');
    const move=key=>grip.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
    const original=frames()[0];
    move('End');
    check(order()==='1230' && frames()[3].dataset.look==='route paper cat','keyboard reorder');
    if(get('board').moveBefore)check(frames()[3]===original,'reorder reloaded frame');
    move('Home');check(order()==='0123','move to first');
    grip.click();check(get('positions').open,'position menu');
    get('move-options').children[2].click();
    check(order()==='1203' && !get('positions').open,'choose position');
    move('Home');
    const rect=cards()[1].getBoundingClientRect();
    const pointer=(name,x,y)=>grip.dispatchEvent(new PointerEvent(name,{button:0,isPrimary:true,
      bubbles:true,pointerId:19,clientX:x,clientY:y}));
    grip.setPointerCapture=()=>{};
    const point=[rect.left+8,rect.top+20];
    pointer('pointerdown',1,1); pointer('pointermove',...point); pointer('pointercancel',...point);
    check(order()==='0123' && !document.querySelector('.dragging'),'cancel drag');
    pointer('pointerdown',1,1); pointer('pointermove',...point); pointer('pointerup',...point);
    check(order()==='1023','pointer reorder');
    move('Home');check(order()==='0123','restore order');
    get('scene-next').click(); await synced(4,'live');
    get('scene-prev').click(); await synced(4,'local');
    check(frames()[0]===original,'scene change replaced iframe');
    select('scene','armed-blocked'); await synced(4,'armed');
    select('scene','live'); await synced(4,'live');
    select('scene','local'); await synced(4,'local');
    check(frames()[0].dataset.look==='route paper cat','adjustment retained');
    for(const name of ['warning','setup','stale','armed']) {
      select('scene',name); await synced(4,name);
    }
    select('scene','failed'); await synced(4,'failed');
    select('scene','damaged'); await synced(4,'damaged');
    select('scene','restored'); await synced(4,'local');
    select('scene','exit-failed'); await synced(4,'liveFailed');
    select('scene','error'); await synced(4,'unknown');
    select('scene','blocked'); await synced(4,'blocked');
    get('pair').click();
    select('right','3'); select('left','2');
    await synced(2,'blocked');
    check(frames().map(f=>f.dataset.id).join('')==='23','pair selection');
    get('swap').click(); await synced(2,'blocked');
    check(frames().map(f=>f.dataset.id).join('')==='32','swap columns');
    check(get('left').value==='3' && get('right').value==='2','sync swapped selectors');
    get('swap').click(); await synced(2,'blocked');
    select('right','2');
    check(get('left').value!==get('right').value,'duplicate selection');
    get('fleet').click();
    await wait(()=>frames().every(f=>f.dataset.page==='fleet'),'device pages');
    get('inspect').click();
    await wait(()=>frames().every(f=>f.dataset.page==='inspect'),'shared navigation');
    document.querySelector('[data-enlarge]').click();
    await synced(1,'blocked');
    const ruler=get('preview-width');
    check(ruler && ruler.type==='range','preview width control');
    if(innerWidth>=1100) {
      const originalFrame=frames()[0];
      for(const width of [320,474]){
        ruler.value=String(width);
        ruler.dispatchEvent(new Event("input"));
        await wait(()=>Math.abs(frames()[0].getBoundingClientRect().width-width)<=1,"width "+width);
        check(originalFrame===frames()[0] && frames()[0].dataset.page==="inspect","resize lost state");
      }
      get('reset-width').click();
      await wait(()=>Math.abs(frames()[0].getBoundingClientRect().width-420)<=1,"width reset");
    }
    get('overview').click();
    document.querySelector('[data-pick]').click();
    check(get('decision').open,'selection dialog');
    check(!localStorage.getItem('wnk-choice-v2'),'not saved until confirmed');
    get('save').click();
    const stored=JSON.parse(localStorage.getItem('wnk-choice-v2'));
    check(stored.last===Number(frames()[0].dataset.id) && stored.looks[String(stored.last)],'saved choice');
    get('close').click();
    get('back').click(); await synced(2,'blocked');
    check(frames().map(f=>f.dataset.id).join('')==='32','return to last pair');
    get('all').click();
    await synced(4,'blocked');
    check(document.querySelectorAll('.selected').length===1,'selection badge');
    get('saved').click(); check(get('decision').open, 'restore');
    check(get('copytext').value.includes('WNK / '),'copy selection');
    get('close').click();
    for (const button of document.querySelectorAll('[data-pick]')) {
      button.click(); if (!get('save').hidden) get('save').click();
      get('close').click();
    }
    const all=JSON.parse(localStorage.getItem('wnk-choice-v2')).looks;
    check(Object.keys(all).length===4 && all[0][1]==='paper' && all[1][1]==='atelier','all four kept');
    document.title='PASS comparison';
  } catch(error) { document.title='FAIL '+error.message; }
})();
"""

DRAFT_CHECKS = r"""
(async()=>{
  const id=k=>document.getElementById(k);
  const frame=()=>document.querySelector("iframe[data-id='2']");
  const tick=()=>new Promise(resolve=>setTimeout(resolve,25));
  const wait=async(condition,message)=>{
    for(let count=0;count<100;count++){if(condition())return;await tick();}
    throw Error(message);
  };
  try{
    const pending=()=>frame()?.dataset.editing==="true" && frame().dataset.look==="ledger night none";
    await wait(pending,"editing");
    id("scene-next").click();
    await wait(()=>pending() && frame().dataset.verdict==="live","scene kept draft");
    id("inspect").click(); await tick();
    if(!pending())throw Error("page change discarded the draft");
    id("gallery-motion").click();
    await wait(()=>frame().dataset.paused==="true","global pause");
    id("pair").click();await tick();id("all").click();
    await wait(()=>pending() && frame().dataset.still==="true","draft retained off stage");
    id("gallery-motion").click();
    await wait(()=>frame().dataset.paused==="false" && frame().dataset.still==="true","own pause retained");
    const card=frame().closest("article");
    if(!card.querySelector("[data-pick]").disabled)throw Error("can save before committing");
    card.querySelector("[data-enlarge]").click();
    await wait(()=>frame()?.dataset.editing==="false" && frame().dataset.look==="ledger night none","commit in solo");
    frame().closest("article").querySelector("[data-pick]").click();
    id("save").click();
    const prefs=JSON.parse(localStorage.getItem("wnk-choice-v2"));
    if(!prefs.still["2"] || prefs.looks["2"][1]!=="night")throw Error("motion preference lost");
    document.title="PASS drafts";
  }catch(e){document.title="FAIL "+e.message;}
})();
"""


class ComparisonTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_draft_across_modes_and_scene_changes(self):
        with tempfile.TemporaryDirectory() as td:
            file = Path(td) / "compare.html"
            exercise = """if(trial.look[0]==='ledger' && trial.generation===1){
                byId('btn-theme').click();document.querySelector('[data-choice=night]').click();byId('low-motion').click();
              }else if(trial.draft && trial.generation===4){byId('done-look').click();}"""
            # Insert in the isolated child itself. Parent JS must not reach into the frame.
            page = build_comparison().replace("  window.addEventListener('message', event => {",
                "  " + " ".join(exercise.splitlines()) + " window.addEventListener('message', event => {")
            self.assertIn("trial.generation===4",page)
            file.write_text(page.replace("</body>", "<script>"+DRAFT_CHECKS+"</script></body>"),encoding="utf-8")
            result = subprocess.run([os.environ["WNK_TEST_BROWSER"], "--headless","--disable-background-networking",
                "--disable-sync","--disable-extensions","--no-first-run","--disable-gpu",f"--user-data-dir={td}/browser",
                "--window-size=1440,900","--virtual-time-budget=8000","--dump-dom",file.as_uri()],
                capture_output=True,check=True,timeout=40)
            self.assertEqual(result.stdout.decode().split("<title>")[1].split("</title>")[0],"PASS drafts")

    def test_offline_only(self):
        for page in (build_comparison(), build(studio=True)):
            self.assertIn("connect-src 'none'", page)
            self.assertIn("form-action 'none'", page)
            self.assertNotIn('allow-same-origin', page)
            self.assertNotIn('src="/', page)
            self.assertNotIn('<!--WIDGET-->', page)

    @unittest.skipUnless(os.environ.get("WNK_TEST_BROWSER"), "set WNK_TEST_BROWSER to Chromium")
    def test_selection_flow(self):
        with tempfile.TemporaryDirectory() as td:
            file = Path(td) / "compare.html"
            page = build_comparison().replace(
                'show(trial.page);',
                '''if (trial.look.join(' ')==='route ocean cat') document.querySelector('[data-choice=paper]').click();
  show(trial.page);'''.replace('\n', ' '))
            self.assertIn("data-choice=paper", page)
            file.write_text(page.replace("</body>", "<script>"+CHECKS+"</script></body>"), encoding="utf-8")
            for width in (390, 1280):
                with self.subTest(width=width):
                    command = [
                        os.environ["WNK_TEST_BROWSER"], "--headless", "--disable-background-networking",
                        "--disable-extensions", "--disable-sync", "--disable-gpu", "--no-first-run",
                        "--hide-scrollbars", f"--window-size={width},800", f"--user-data-dir={td}/profile-{width}",
                        "--virtual-time-budget=18000", "--dump-dom", file.as_uri(),
                    ]
                    for expected in ("PASS comparison", "PASS restored"):
                        result = subprocess.run(command, capture_output=True, check=True, timeout=40)
                        title = result.stdout.decode().split("<title>")[1].split("</title>")[0]
                        self.assertEqual(title, expected)
