"""Build a self-contained, disconnected UI gallery from the actual shipped files."""
import argparse
import json
from base64 import b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui"

STUDIO = """
<section id="studio" aria-label="外观试衣间">
  <span class="kicker">WNK　·　离线动态版</span>
  <h1>巡线台 · 外观</h1>
  <p>切换外观和场景，体验同一组模拟数据。这里不会读取设备或写入网络设置。</p>
  <div class="editions">
    <button data-preset="route ocean cat"><i></i><span>01　暖纸巡线<small>岬灯猫 · 纸墨浅色</small></span></button>
    <button data-preset="grid atelier operator"><i></i><span>02　经典仪表<small>巡线员 · 并排卡片</small></span></button>
    <button data-preset="ledger paper none"><i></i><span>03　暖砂清单<small>无角色 · 高密度阅读</small></span></button>
    <button data-preset="focus iris cat"><i></i><span>04　炭黑专注<small>大图 · 暖炭深色</small></span></button>
  </div>
  <label>模拟场景
    <select id="scenario">
      <option value="local">本机通过</option><option value="live">已验证出口</option>
      <option value="setup">首次配置</option><option value="blocked">本机中断</option>
      <option value="warning">非阻断提醒</option><option value="stale">数据过期</option>
      <option value="armed">等待确认</option><option value="failed">回滚失败</option>
      <option value="armed-blocked">待确认且有阻断</option><option value="damaged">记录异常</option>
      <option value="restored">已恢复</option><option value="exit-failed">出口验证失败</option>
      <option value="error">检查服务异常</option>
    </select>
  </label>
  <p>点小窗右上角的「外观」微调配色、布局和角色。试搭时可按住按钮，对比修改前后。</p>
</section>
<script>
// A poll should read the same countdown, not open another 42-second window.
document.getElementById('scenario').addEventListener('change',event=>{
  window.previewDeadline=event.target.value.startsWith('armed') ? Math.floor(Date.now()/1000)+42 : 0;
});
</script>
"""

CSS = """
body{display:grid;grid-template-columns:326px minmax(0,500px);justify-content:center;align-items:start;
  gap:clamp(38px,7vw,108px);padding:clamp(24px,6vh,76px) 24px;min-height:100vh}
.widget-stage{padding:0;min-height:0;align-items:start}
#studio{padding:22px 0}
.kicker{font-size:12px;font-weight:600;letter-spacing:.1em;color:var(--key)}
#studio h1{font-size:28px;letter-spacing:.01em;line-height:1.28;margin:10px 0}
#studio p{font-size:14px;line-height:1.7;color:var(--secondary);margin:12px 0 21px;text-wrap:pretty}
.editions{display:grid;gap:10px;margin:24px 0}
.editions button{position:relative;display:flex;justify-content:flex-start;align-items:center;gap:14px;padding:7px;
  text-align:left;background:var(--paper);border:1px solid var(--line);border-radius:16px;color:var(--ink);font-weight:650}
.editions button:not(:disabled):hover,.editions [aria-pressed=true]{border-color:var(--key);background:var(--raised)}
.editions [aria-pressed=true]::after{content:"✓";margin-left:auto;padding-right:9px;color:var(--key)}
.editions i{width:94px;aspect-ratio:1.65;border-radius:10px;flex:none;background:var(--well) var(--atlas) 0 4%/202% auto no-repeat}
.editions button:nth-child(2) i{background-position:100% 4%}
.editions button:nth-child(3) i{background-position:0 94%}
.editions button:nth-child(4) i{background-position:100% 94%}
.editions small{display:block;margin-top:6px;font-size:13px;font-weight:450;color:var(--dim)}
#studio label{display:flex;align-items:center;justify-content:space-between;gap:12px;white-space:nowrap}
#scenario{width:65%;background:var(--paper);color:var(--ink);border:1px solid var(--line);padding:9px 11px}
@media(max-width:850px){
  body{display:block;padding:0 0 20px}
  #studio{max-width:510px;margin:auto;padding:16px}
  #studio h1{font-size:21px;margin:5px 0}
  #studio p{font-size:13px;margin:6px 0 10px}
  .editions{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin:12px 0}
  .editions button{font-size:13px;gap:7px;padding:6px;white-space:nowrap}
  .editions i{width:min(30%,58px)}
  .editions small,.editions [aria-pressed=true]::after{display:none}
}
"""

FIXTURE = """
const presetButtons=document.querySelectorAll('[data-preset]');
function syncPreset() {
  const {layout,theme,avatar}=document.documentElement.dataset;
  for(const b of presetButtons) b.setAttribute('aria-pressed',String(b.dataset.preset===[layout,theme,avatar].join(' ')));
}
for(const button of presetButtons) button.onclick=()=>{
  const pick=document.getElementById('preset');
  pick.value=button.dataset.preset.split(' ')[0];
  pick.dispatchEvent(new Event('change',{bubbles:true}));
  syncPreset();
};
document.addEventListener('click',syncPreset);
document.addEventListener('change',syncPreset);
document.querySelector('#scenario').onchange=()=>{
  if(document.documentElement.dataset.screen==="fleet"){
    if(document.querySelector("#intent").open)document.querySelector("#cancel-intent").click();
    if(!document.querySelector("#fleet-form").hidden)document.querySelector("#link-cancel").click();
    document.querySelector("#fleet-refresh").click();
  }
  document.querySelector('#btn-offline').click();
};
document.querySelectorAll('#vps-server,#vps-cred,#vps-sni,#btn-save-vps').forEach(el=>el.disabled=true);
document.querySelector('#vps-cc').pattern='[a-zA-Z]{2}';
document.querySelector('#vps-form').onsubmit=e=>e.preventDefault();
document.querySelector('#vps-server').placeholder='demo.example.test';
document.querySelector('#vps-cred').placeholder='••••••••';
document.querySelector('#vps-sni').placeholder='demo.example.test';
// The simulated save has no data path to the production submit handler.
const rehearse=document.createElement('button');
rehearse.id='rehearse-save';
rehearse.type='button';
rehearse.className='btn-full';
const saveButton=document.getElementById('btn-save-vps');
saveButton.hidden=true;
saveButton.after(rehearse);
const demoLabel=()=>{
  const en=document.documentElement.lang==='en';
  rehearse.textContent=en?'Rehearse saving':'预演保存流程';
  document.querySelector('#node-hint').textContent=en?'Try a protocol, port and region. Address and credentials stay locked. Nothing is saved.':'可试填协议、端口和地区。地址和凭据已锁定，预演不会写入。';
};
new MutationObserver(demoLabel).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
rehearse.onclick=async()=>{
  const form=document.querySelector('#vps-form');
  if (!form.reportValidity()) return;
  const en=document.documentElement.lang==='en';
  const summary=[document.querySelector('#vps-proto').selectedOptions[0].textContent,
    document.querySelector('#vps-port').value,document.querySelector('#vps-cc').value.toUpperCase()].filter(Boolean).join(' · ');
  const accepted=await WardControls.confirmIntent(en?'Simulate save':'模拟保存',
    summary+'\\n\\n'+(document.querySelector('#scenario').value==='setup'
      ? (en?'All three files would be created. Preview only.':'首次保存将创建这三份文件。这是预演，不会写入本机。')
      : en?'This would replace the local node file with one primary node. No settings will be written in this preview.':
    '正式保存会用一个主节点替换本机节点文件，包含已有备用节点。这里只演示确认流程，不写入任何文件。'),
    document.querySelector('#scenario').value==='setup'
      ?{machine:'create',nodes:'create',rendered:'create'}
      :{machine:'update',nodes:'replace',rendered:'regenerate'});
  if (accepted) {
    const hint=document.querySelector('#node-hint');
    hint.textContent=en?'Rehearsal complete. No settings changed.':'预演完成，未更改配置。可继续查看脱敏预览。';
    hint.scrollIntoView({block:'nearest'});
  }
};
demoLabel();
let checkingExit=false;
document.querySelector('#btn-live').addEventListener('click',()=>{ checkingExit=true; },true);
new MutationObserver(()=>{
  if(checkingExit && document.querySelector('#intent').open){
    document.querySelector('#intent-message').textContent=document.documentElement.lang==='en'
      ?'Simulate a verified exit using sample data? No outside connection will be made.'
      :'用示例数据模拟一次出口验证？不会真的联网。';
  }
  checkingExit=false;
}).observe(document.querySelector('#intent'),{attributes:true,attributeFilter:['open']});
document.documentElement.style.setProperty('--atlas','url("'+document.getElementById('scene-image').src+'")');
window.fetch=async (path,opts={})=>{
  if(opts.method && opts.method!=='GET') throw Error('No writes in preview');
  const scene=document.querySelector('#scenario').value;
  const respond=(data,ok=true)=>({ok,json:async()=>data});
  if(path==='/api/doctor') return respond({summary:{ready:2,total:2,all_ready:true},items:[
    {name:'mihomo',status:'ready',ready:true,detail:'Service available'},
    {name:'ProxyBridge',status:'ready',ready:true,detail:'Windows'}]});
  if(path==='/api/agent/inspect') return respond({
    ok:true,platform:'windows',arch:'amd64',macos_major:0,configured:scene!=='setup',config_corrupted:false,
    can_apply_os_proxy:true,can_auto_install_mihomo:true,has_brew:false,has_winget:true,
    mihomo:{installed:true,listening:scene!=='blocked'&&scene!=='setup',controller_ok:scene!=='blocked'&&scene!=='setup',port:7897},
    vps:{ready:scene!=='setup',status:scene==='setup'?'missing':'configured',node_count:scene==='setup'?0:2},
    tailscale:{installed:true,enabled:true,ready:true},
    per_app_router:{kind:'proxybridge',configured:'proxybridge',installed:true,ready:scene!=='warning'},
    remote_desktop:{detected:[],current:'sunlogin'},expected_country:'US',import_candidates:[],
    fuse:{status:scene==='armed'?'armed':scene==='failed'?'rollback_failed':'idle',remaining_sec:scene==='armed'?42:0},
    verify:{ok:scene!=='blocked'&&scene!=='setup',blocking_codes:scene==='blocked'?['proxy-down']:[],warning_codes:scene==='warning'?['per-app-router-inactive']:[]}
  });
  if(path.startsWith('/api/preview?')) return respond({ok:true,filename:'example',source:'demo',content:'# Offline preview'});
  if(!path.startsWith('/api/status?'))throw Error('Unsupported operation');
  if(path.endsWith('=1')) window.dispatchEvent(new Event('preview-live'));
  const timestamp=Math.floor(Date.now()/1000)-(scene==='stale'?300:0);
  if(scene==='error') return respond(window===parent?{ok:false}:{ok:false,timestamp,fuse:{status:'idle'}},false);
  const blocked=['blocked','armed-blocked'].includes(scene), warning=scene==='warning', configured=scene!=='setup';
  const live=scene==='live'||path.endsWith('=1');
  const failedExit=scene==='exit-failed'&&!live;
  const seconds=window.previewDeadline ? window.previewDeadline-timestamp : 42;
  const f=['armed','armed-blocked'].includes(scene) ? (seconds>0 ? {status:'armed',remaining_sec:seconds} : {status:'rolled_back'})
      : {status:({failed:'rollback_failed',damaged:'corrupted',restored:'rolled_back'})[scene]||'idle'};
  const codes=blocked?[{code:'proxy-down',blocking:true,message:'本机服务未响应'}]:
     failedExit?[{code:'egress-country-mismatch',blocking:true,message:'实测地区与预期不符'}]:
     warning?[{code:'per-app-router-inactive',blocking:false,message:'按应用转发未启动'}]:[];
  const report={ok:!blocked&&!failedExit,platform:'Windows',machine:'Studio-01',issues:codes,shell_fail_open:[],
    mihomo:{port:7897,listening:!blocked,controller_ok:!blocked,runtime_mode:'rule',controller_loopback:true,
      port_owner_ok:true,pinned_now:scene==='live'?'Harbor B':'Harbor A',pinned_group:'MAIN',pinned_ok:!blocked,
      alive_nodes:blocked?0:2,topology_cycles:[],direct_fallback_groups:[]},
    mihomo_config:{tun_enabled:false,ipv6_disabled:true,quic_udp443_reject:true,stun_udp_reject:true,
      google_stun_shadowed:false,missing_google_pinned:[],cidr_before_protected:[],dns_local_plain:false,
      geoip_cn_no_resolve:true,missing_remote_bypass:[]},
    tailscale:{installed:true,status_ok:true,exit_active:false},
    per_app_router:{kind:'ProxyBridge',state:warning?'inactive':'active'}};
  return respond({configured,report:configured?report:null,timestamp,host:'Studio-01',platform:'Windows',fuse:f,
    config_revision:'sample-'+(failedExit?'failed':'normal'),
    presentation:{version:1,sampled_at:timestamp,local:!configured?'unconfigured':blocked?'blocked':warning?'warning':'pass',
      live:failedExit?'failed':live?'pass':'not_run',warnings:Number(warning),primary_issue:codes[0]?.code||null}});
};
"""


def build(studio=True, checks=""):
    def read(name):
        return (UI / name).read_text(encoding="utf-8")

    html = read("index.html")
    policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'"
    html = html.replace('<link rel="stylesheet" href="/style.css" />',
                        f'<meta http-equiv="Content-Security-Policy" content="{policy}"><style>{read("style.css")}{CSS if studio else ""}</style>')
    html = html.replace('<link rel="stylesheet" href="/ward-motion.css" />', f'<style>{read("ward-motion.css")}</style>')
    html = html.replace('<link rel="stylesheet" href="/ward-fleet.css" />', f'<style>{read("ward-fleet.css")}</style>')
    html = html.replace('<link rel="stylesheet" href="/ward-inside.css" />', f'<style>{read("ward-inside.css")}</style>')
    html = html.replace('<link rel="stylesheet" href="/ward-agent.css" />', f'<style>{read("ward-agent.css")}</style>')
    html = html.replace('url("/coast.webp")', 'none')
    # A minimal installation can have the web UI but no desktop art bundle.
    try:
        actions = b64encode((ROOT / "widgets/ward-actions.png").read_bytes()).decode()
        face = f'url("data:image/png;base64,{actions}")'
    except OSError:
        face = "none"
    html = html.replace('url("/ward-actions.png")', face)
    atlas = b64encode((UI / "coast.webp").read_bytes()).decode()
    html = html.replace('src="/coast.webp"', f'src="data:image/webp;base64,{atlas}"')
    pin = b64encode((UI / "rowan-pin.webp").read_bytes()).decode()
    html = html.replace('src="/rowan-pin.webp"', f'src="data:image/webp;base64,{pin}"')
    html = html.replace("<body>", "<body>" + (STUDIO if studio else '<div id="scenario" hidden></div>'))
    for name in ("ward-state.js", "ward-text.js", "ward-evidence.js", "ward-clips.js", "ward-motion.js", "ward-controls.js",
                 "ward-mesh.js", "ward-paint.js", "ward-scene.js", "ward-fleet.js", "ward-agent.js", "ward-pilot.js"):
        html = html.replace(f'<script src="/{name}"></script>', f'<script>{read(name)}</script>')
    devices = (ROOT / "tests/fleet-rehearsal.js").read_text(encoding="utf-8")
    pilot = b64encode((UI / "rowan.k2d").read_bytes()).decode()
    html = html.replace("</head>", f'<script id="pilot-data" type="application/octet-stream">{pilot}</script></head>')
    html = html.replace('<script src="/app.js"></script>', f'<script>{FIXTURE}\n{devices}</script><script>{read("app.js")}</script><script>syncPreset();{checks}</script>')
    assert 'src="/' not in html and 'href="/' not in html
    return html


def comparison_frame():
    """Return the same sandboxed, simulated widget for both comparison pages."""
    frame = build(studio=False, checks=(ROOT / "tests/compare-frame.js").read_text(encoding="utf-8"))
    anchor = '<div id="scenario" hidden></div>'
    assert frame.count(anchor) == 1
    frame = frame.replace(anchor, anchor + """<script>
const trial=/*TRIAL*/;
document.documentElement.dataset.boardMotion=trial.paused?'still':'auto';
document.getElementById('scenario').value=trial.scene;
window.previewDeadline=trial.deadline;
</script><style>
  body,.widget-stage{min-height:0;padding:0}
  .widget-stage{align-items:start}
  html,body{scrollbar-width:thin}
  .widget{border-radius:0;border:0;box-shadow:none;min-height:0}
</style>""")
    return frame


def build_comparison():
    frame = comparison_frame()
    # A data block, not executable text inside the parent page.
    encoded = json.dumps(frame, ensure_ascii=False).replace("<", "\\u003c")
    template = (ROOT / "tests/compare.html").read_text(encoding="utf-8")
    motion = "\n".join((UI / name).read_text(encoding="utf-8") for name in ("ward-clips.js","ward-motion.js"))
    return template.replace("<!--WIDGET-->", encoded).replace("<!--CONTROL-MOTION-->", f"<script>{motion}</script>")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--compare", action="store_true", help="Compare four live previews side by side")
    args.add_argument("output", type=Path)
    options = args.parse_args()
    page = build_comparison() if options.compare else build()
    with options.output.open("x", encoding="utf-8") as stream:
        stream.write(page)
