const test = require("node:test");
const assert = require("node:assert/strict");
const {create, sample, scene} = require("../ui/ward-mesh.js");

test("every avatar setting selects its own scene, never an adjacent tile", () => {
  assert.equal(scene({layout:"route",theme:"ocean",avatar:"cat"}),0);
  assert.equal(scene({layout:"grid",theme:"atelier",avatar:"operator"}),1);
  assert.equal(scene({layout:"focus",theme:"iris",avatar:"none"}),2);
  assert.equal(scene({layout:"focus",theme:"night",avatar:"cat"}),3);
  assert.equal(scene({layout:"ledger",theme:"iris",avatar:"cat"}),3);
});

test("the runtime's Cubism motion3 curves have usable durations, samples and exact segment counts", () => {
  const {clips,at}=require("../ui/ward-clips.js");
  assert.equal(Object.keys(clips).length,8);
  for(const [name,clip] of Object.entries(clips)){
    const {Version,Meta,Curves}=JSON.parse(JSON.stringify(clip));
    assert.equal(Version,3);
    assert.ok(Meta.Duration>0 && Meta.Fps>0);
    assert.equal(Meta.CurveCount,Curves.length);
    if(Meta.Loop)assert.deepEqual(at(name,-.5),at(name,Meta.Duration-.5));
    let pointCount=0, segmentCount=0;
    const seen=new Set();
    for(const {Target,Id,Segments:s} of Curves){
      assert.equal(Target,"Parameter");
      assert.match(Id,/^Param[A-Za-z]+$/);
      assert.ok(!seen.has(Id)); seen.add(Id);
      assert.equal(s[0],0);
      assert.equal(s[s.length-2],Meta.Duration);
      assert.ok(s.every(Number.isFinite));
      if(Meta.Loop)assert.equal(s[1],s.at(-1));
      pointCount++;
      for(let i=2;i<s.length;i+=3){
        assert.equal(s[i],0);
        assert.ok(s[i+1]>s[i-2]);
        segmentCount++;pointCount++;
      }
      assert.equal(at(name,0)[Id],s[1]);
      assert.equal(at(name,Meta.Duration)[Id],s.at(-1));
    }
    assert.equal(Meta.TotalPointCount,pointCount);
    assert.equal(Meta.TotalSegmentCount,segmentCount);
  }
  assert.equal(at("idle",2.55).ParamEyeLOpen,0);
  assert.equal(at("control-press",.1).ParamControlPress,1);
  assert.equal(at("control-release",.4).ParamControlPress,0);
  assert.ok(at("pilot",.25).ParamMouthForm>0);
  const wink=sample(3,.66,{reaction:at("iris",.4)});
  assert.ok(wink.blink>.9 && wink.blink+wink.wink<.2);
  assert.ok(at("beacon",.36).ParamBeaconLight===1);
});

function nearest(mesh,x,y) {
  let result, error = Infinity;
  for (let i=0;i<mesh.uv.length;i+=2) {
    const d=(mesh.uv[i]-x)**2+(mesh.uv[i+1]-y)**2;
    if (d<error) {result=i;error=d;}
  }
  return result;
}

test("each eye closes independently of the horizon; the scarf or grass moves at rest", () => {
  for (const [id,x,top,bottom] of [[0,518,147,186],[0,416,176,214],[1,488,131,146],
    [1,436,155,169],[3,530,132,164],[3,438,124,146]]) {
    const m=create(id);
    const a=nearest(m,x,top), b=nearest(m,x,bottom);
    const state=sample(id,0);
    m.pose({...state,blink:0});
    const open=m.xy[b+1]-m.xy[a+1];
    m.pose({...state,blink:1});
    assert.ok(m.xy[b+1]-m.xy[a+1]<open*.24,"unclosed eye "+id+" / "+x);
  }
  for (const id of [0,1,2,3]) {
    const m=create(id);
    m.pose(sample(id,0));
    const first=m.xy.slice();
    m.pose(sample(id,1.5));
    assert.ok(m.xy.some((v,i)=>Math.abs(v-first[i])>1.2),"static scene "+id);
    assert.ok(m.indices.length>5000);
    assert.equal(m.xy.length,m.columns*m.rows*2);
  }
});

test("extreme poses stay on the canvas without torn or inverted triangles", () => {
  const {at,clips,reactions}=require("../ui/ward-clips.js");
  for (const id of [0,1,2,3]) {
    const m=create(id);
    for(let p=0;p<100;p++) {
      const reaction=at(reactions[id],p/100*clips[reactions[id]].Meta.Duration);
      const expression=sample(id,p*.77,{x:p%2?1:-1,y:p%4<2?-1:1,alert:p%2,press:p%2,
        pet:reaction.ParamMouthForm || reaction.ParamBeaconLight || 0, reaction});
      m.pose(p<20?{...expression,blink:(p%5)/4,wink:0}:expression);
      let worst=Infinity;
      for(let i=0;i<m.indices.length;i+=3) {
        const a=m.indices[i]*2,b=m.indices[i+1]*2,c=m.indices[i+2]*2, xy=m.xy;
        const cross=(xy[b]-xy[a])*(xy[c+1]-xy[a+1])-(xy[b+1]-xy[a+1])*(xy[c]-xy[a]);
        worst=Math.min(worst,cross);
      }
      assert.ok(worst>0,"fold scene="+id+" pose="+p+" min="+worst);
      for(let i=0;i<m.xy.length;i+=2) {
        if(m.uv[i]===0 || m.uv[i]===768 || m.uv[i+1]===0 || m.uv[i+1]===512){
          assert.equal(m.xy[i],m.uv[i]);
          assert.equal(m.xy[i+1],m.uv[i+1]);
        }
      }
    }
  }
});
