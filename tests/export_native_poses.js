// Sample the same two rigs the browser uses. Native clients only need their PNG
// decoder and a cropped view of this sheet; no GPU, timer or new runtime.
"use strict";
const fs=require("node:fs"), path=require("node:path");
const {pathToFileURL}=require("node:url");
const {execFileSync}=require("node:child_process");
if(!process.env.WNK_TEST_BROWSER || process.argv.length!==3) {
  throw Error("Set WNK_TEST_BROWSER to a trusted Chromium executable; pass a new output directory.");
}
const out=path.resolve(process.argv[2]), ui=path.resolve(__dirname,"../ui");
fs.mkdirSync(out);
const file=path.join(out,"render.html");
const embed=(name,encoding="base64")=>fs.readFileSync(path.join(ui,name),encoding);
const html=[
  '<!doctype html><html data-screen="fleet" data-avatar="operator"><meta charset="utf-8">',
  '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; img-src data:">',
  '<body><div class="cover"><button id="pilot-touch"><canvas width="368" height="352"></canvas></button></div>',
  '<div id="fleet-message"></div><img id="illustration" src="data:image/webp;base64,'+embed("coast.webp")+'">',
  '<img id="pin-layer" src="data:image/webp;base64,'+embed("rowan-pin.webp")+'">',
  '<img id="charms" src="data:image/png;base64,'+embed("../assets/ward-charms.png")+'">',
  '<img id="depth" src="data:image/png;base64,'+embed("../assets/ward-charms-depth.png")+'">',
  '<script id="pilot-data" type="application/octet-stream">'+embed("rowan.k2d")+'</script>',
  '<script>let clock=0,redraw; Object.defineProperty(performance,"now",{value:()=>clock});',
  'const WardMotion={paused:()=>false,onInput(){},watch(fn){redraw=fn;fn();}};',
  ...["clips","mesh","paint","pilot"].map(n=>embed("ward-"+n+".js","utf8")),
  enamel.toString(),"("+render.toString()+")();</script></body></html>",
].join("\n");
fs.writeFileSync(file,html,{flag:"wx"});
const dom=execFileSync(process.env.WNK_TEST_BROWSER,[
  "--headless","--disable-extensions","--disable-background-networking","--disable-gpu","--no-first-run",
  "--user-data-dir="+path.join(out,"profile"),"--virtual-time-budget=30000","--dump-dom",pathToFileURL(file).href,
],{maxBuffer:24*1024*1024,timeout:45000,windowsHide:true,encoding:"utf8"});
const results=dom.match(/<output>([A-Za-z0-9+/= ]+)<\/output>/)?.[1].split(" ");
const files=["ward-poses.png","ward-pin.png","ward-actions.png"];
if(results?.length!==files.length)throw Error("No complete pose export");
for(const [i,name] of files.entries()){
  const bytes=Buffer.from(results[i],"base64");
  fs.writeFileSync(path.join(out,name),bytes,{flag:"wx"});
  console.log(name,bytes.length);
}

function render(){
  const byId=id=>document.getElementById(id);
  const actor=byId("pilot-touch"), picture=byId("illustration"), pin=byId("pin-layer");
  const ready=setInterval(()=>{
    if(!actor.dataset.layers || !picture.naturalWidth || !pin.naturalWidth)return;
    if([...document.images].some(img=>!img.naturalWidth))return;
    clearInterval(ready);
    const stage=actor.querySelector("canvas"), box=actor.getBoundingClientRect();
    const sheet=document.createElement("canvas"), ctx=sheet.getContext("2d");
    sheet.width=512;sheet.height=2560;
    const tileArt=document.createElement("canvas"), meshes=[0,1,2,3].map(WardMesh.create);
    const print=WardPaint.software(tileArt,picture,768);
    function stamp(tile,source,left,top,size,mirror=false){
      ctx.save();ctx.translate(tile%4*128,Math.floor(tile/4)*128);
      ctx.beginPath();ctx.arc(64,64,62,0,2*Math.PI);ctx.clip();
      const sea=ctx.createLinearGradient(0,0,0,128);
      sea.addColorStop(0,"#183f54");sea.addColorStop(1,"#306672");
      ctx.fillStyle=sea;ctx.fillRect(0,0,128,128);
      // In the upper-left corner both human guides face inward, never at the viewer.
      if(mirror){ctx.translate(128,0);ctx.scale(-1,1);}
      ctx.drawImage(source,left,top,size,size,0,0,128,128);
      ctx.lineWidth=3;ctx.strokeStyle="#ffdf9f9a";ctx.stroke();ctx.restore();
    }
    // 0..8: nine gaze directions. 9..11: blink. 12..14: greeting.
    // 15: still. Each group of four rows is a complete, independently selectable role.
    for(let i=0;i<16;i++){
      const x=i===15?0:i%3-1,y=i<9?Math.floor(i/3)-1:0;
      const happy=i>=12 && i<15, blink=i>=9 && i<12;
      const t=blink?2.56:happy ? .49 : 0;
      for(const [scene,slot,left,size] of [[0,0,298,438],[1,2,332,416],[2,3,353,413],[3,4,283,446]]){
        const reaction=happy?WardClips.at(WardClips.reactions[scene],t):{};
        const mesh=meshes[scene];
        mesh.pose(WardMesh.sample(scene,t,{x:scene===1?-x:x,y,pet:happy?1:0,reaction}));
        print(mesh,scene);
        stamp(i+slot*16,tileArt,left,0,size,scene===1);
      }
      const end=(i+1)*10800+t*1000;
      clock=end-900;
      actor.onpointermove({clientX:box.left+box.width*(1-x)/2,clientY:box.top+box.height*(y+1)/2});
      for(let j=0;j<=9;j++){
        clock=end-900+100*j;
        if(happy && j===4)actor.click();
        redraw();
      }
      stamp(i+16,stage,51,1,266,true);
    }
    const icon=document.createElement("canvas");
    icon.width=132;icon.height=160;
    icon.getContext("2d").drawImage(pin,0,0,132,160);
    const result=document.createElement("output");
    const actions=enamel(byId("charms"),byId("depth"),pin);
    result.textContent=[sheet,icon,actions].map(canvas=>canvas.toDataURL().split(",")[1]).join(" ");
    document.body.append(result);
  },4);
}

// The prop pass already has alpha, so project the "objects" depth, not a
// face mesh. Each charm floats above the enamel. Labels stay native/live.
function enamel(color,depth,pin){
  const sheet=document.createElement("canvas"), p=sheet.getContext("2d");
  sheet.width=1024;sheet.height=288;
  p.imageSmoothingQuality="high";
  const tile=document.createElement("canvas"), t=tile.getContext("2d",{willReadFrequently:true});
  tile.width=tile.height=320;
  const ramps=[["#299f98","#146366","#0c414d"],["#d18343","#934527","#613020"],
    ["#888acb","#4e558c","#333762"],["#526472","#384857","#293742"]];
  function gradient(stops,top=2,bottom=83){
    const g=p.createLinearGradient(0,top,0,bottom);
    for(const [i,v] of stops.entries())g.addColorStop(i/(stops.length-1),v);
    return g;
  }
  function plate(x,y,w,h,r,fill){
    p.beginPath();p.roundRect(x,y,w,h,r);p.fillStyle=fill;p.fill();
  }
  function layer(source,x){
    t.clearRect(0,0,320,320);
    t.drawImage(source,x,694,320,320,0,0,320,320);
    return t.getImageData(0,0,320,320).data;
  }
  for(let row=0;row<3;row++){
    const x=[17,347,693][row], pigments=layer(color,x), z=layer(depth,x);
    const relief=t.createImageData(320,320), out=relief.data;
    for(let state=0;state<4;state++){
      const hover=state===1, down=state===2, off=state===3;
      const lift=hover?-3:down?5:0, angle=hover?1:down?-.6:0;
      const ramp=ramps[off?3:row];
      // Backproject into the source; a nearer enamel edge travels farther.
      for(let i=0;i<320*320;i++){
        const k=4*i, d=Math.min(1,(255-z[k])/55);
        const col=i%320-Math.round(angle*d*12), line=Math.floor(i/320)+Math.round(angle*d*5);
        if(col<0||col>=320||line<0||line>=320){out[k+3]=0;continue;}
        const j=4*(col+line*320);
        const grey=(pigments[j]+pigments[j+1]*2+pigments[j+2])/4;
        for(let c=0;c<3;c++)out[k+c]=off ? .8*grey+.2*pigments[j+c] : pigments[j+c]*(1+angle*.16*d);
        out[k+3]=pigments[j+3];
      }
      t.putImageData(relief,0,0);
      p.save();p.translate(state*256,row*96);
      // Brushed bronze rim, recessed lower lip, a soft reflected sky at the top.
      plate(3,10,250,83,25,"#03101abb");
      plate(3,8,250,81,24,gradient(off?["#51616a","#344752"]:["#a8895e","#604631","#362b24"]));
      p.translate(0,lift);
      plate(3,5,250,79,24,gradient(off?["#81909a","#536774"]:["#ffe8ad","#b79364","#6a503a","#c09866"]));
      plate(6,8,244,73,21,gradient(ramp));
      plate(9,11,238,64,19,gradient([hover?"#ffffff4a":"#ffffff20","#ffffff00","#02182725"]));
      plate(20,9,214,1.8,1,gradient(["#fffadaba","#fffada00"],9,11));
      p.save();
      p.translate(46,43);p.rotate(hover ? -.12 : down ? .07 : 0);
      p.shadowColor="#071219aa";p.shadowBlur=4;p.shadowOffsetY=down?1:4;
      const size=hover?69:down?58:63;
      p.drawImage(tile,-size/2,-size/2,size,size);
      p.restore();
      if(hover)p.drawImage(pin,223,3,23,28);
      p.restore();
    }
  }
  return sheet;
}
