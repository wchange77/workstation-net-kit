"""Write a local art proof: four coastal scenes and the public Forge navigator."""
import argparse
from base64 import b64encode
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "ui"


def build():
    def embed(name):
        return b64encode((UI / name).read_bytes()).decode()

    runtime = "\n".join((UI / ("ward-" + part + ".js")).read_text(encoding="utf-8")
                         for part in ("clips", "motion", "mesh", "paint", "scene", "pilot"))
    return """<!doctype html><html lang="zh-CN" data-screen="fleet" data-avatar="operator"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>巡线员 · 原画与动作校样</title><style>""" + (UI / "ward-motion.css").read_text(encoding="utf-8") + """
*{box-sizing:border-box}body{margin:6vh auto;background:#0b1b26;color:#fffaef;width:min(92vw,768px);font:15px/1.7 sans-serif}
.cover{position:relative;aspect-ratio:3/2;overflow:hidden;border-radius:24px;background:radial-gradient(#446e78,#17303e)}
#scene-image,#ward-rig{position:absolute;width:100%;inset:0}#scene-image{width:200%;height:200%}
[data-avatar=operator] #scene-image{left:-100%}[data-avatar=none] #scene-image{top:-100%}[data-layout=focus] #scene-image{top:-100%;left:-100%}
#ward-widget #scene-touch,#pilot-touch{position:absolute;inset:0;width:100%;height:100%;background:none;padding:0}canvas{display:block;width:100%}
#pilot-touch canvas{height:100%;width:auto;max-width:100%;margin:auto}
[data-pilot=on] #scene-image{visibility:hidden}button{padding:9px 15px;border:0;border-radius:16px;background:#294554;color:inherit;cursor:pointer}
button[aria-pressed=true]{background:#acecda;color:#12382e}nav{display:flex;gap:7px;flex-wrap:wrap;margin:16px 0}
</style><h1>海岸巡线员</h1><div id="ward-widget" class="cover"><img alt="" id="scene-image" src="data:image/webp;base64,""" + embed("coast.webp") + """">
<div id="ward-rig" hidden></div><button id="scene-touch" hidden></button>
<button id="pilot-touch" hidden><canvas width="736" height="704"></canvas></button></div>
<nav><button>深海</button><button>晴空</button><button>暖砂</button><button>紫藤</button><button aria-pressed="true">巡线员</button></nav>
<button id="pause" aria-pressed="false">暂停动效</button>
<p id="fleet-message" role="status">移动指针或轻触角色。此页只播放动作，不读取设备。</p>
<script type="application/octet-stream" id="pilot-data">""" + embed("rowan.k2d") + """</script><script>
const WardControls={notify:text=>document.getElementById("fleet-message").textContent=text};
document.getElementById("pause").onclick=event=>{
  const still=document.documentElement.dataset.motion!=="still";
  document.documentElement.dataset.motion=still?"still":"auto";event.target.textContent=still?"恢复动效":"暂停动效";event.target.setAttribute("aria-pressed",String(still));
};
const choices=Array.from(document.querySelectorAll("nav button"));
choices.forEach((b,i)=>b.onclick=()=>{
  Object.assign(document.documentElement.dataset,{screen:i===4?"fleet":"overview",layout:i===3?"focus":"route",avatar:["cat","operator","none","cat","operator"][i]});
  for(const item of choices)item.setAttribute("aria-pressed",String(b===item));
});
""" + runtime + "</script></html>"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with parser.parse_args().output.open("x", encoding="utf-8") as out:
        out.write(build())
