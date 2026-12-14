// Original Coast keyframes. File layout: Live2D/CubismSpecs, FileFormats/motion3.json.md.
// One data source for local playback and the optional motion3 export. Times are in seconds.
const WardClips = (() => {
  "use strict";
  function motion(Duration,tracks,Loop=false) {
    let points=0;
    const Curves=Object.entries(tracks).map(([Id,keys])=>{
      const Segments=[0,keys[0]];
      for(let i=1;i<keys.length;i+=2) Segments.push(0,keys[i],keys[i+1]);
      points+=(keys.length+1)/2;
      return {Target:"Parameter",Id,Segments};
    });
    return {Version:3,Meta:{
      Duration,Fps:30,Loop,AreBeziersRestricted:true,FadeInTime:0,FadeOutTime:0,
      CurveCount:Curves.length,TotalSegmentCount:points-Curves.length,TotalPointCount:points,
      UserDataCount:0,TotalUserDataSize:0,
    },Curves,UserData:[]};
  }

  const blink=[1, 2.42,1, 2.55,0, 2.61,.06, 2.74,1, 6.79,1, 6.9,0, 7.06,1, 7.21,.23, 7.34,1, 10.8,1];
  const clips={
    idle:motion(10.8,{
      ParamEyeLOpen:blink,ParamEyeROpen:blink,
      ParamEyeBallX:[0, 1.3,.18, 2.3,.13, 2.65,-.18, 4.3,-.14, 5.2,.05, 7.13,.05, 7.44,.22, 9.8,.08, 10.8,0],
      ParamEyeBallY:[0, 1.8,.07, 2.55,.05, 3.8,-.1, 5.7,-.08, 7.3,.1, 9,.07, 10.8,0],
      ParamAngleX:[0, 1.5,4.6, 2.4,4, 3.1,-1, 4.6,-4.5, 6.3,-1.1, 7.7,4.9, 9.1,2.8, 10.8,0],
      ParamBreath:[.5,.9,1,1.8,.5,2.7,0,3.6,.5,4.5,1,5.4,.5,6.3,0,7.2,.5,8.1,1,9,.5,9.9,0,10.8,.5],
      ParamHairFront:[0,.7,.93,1.6,.16,2.7,-.7,3.5,-.2,4.4,.75,5.4,0,6.5,-.88,7.2,0,8.1,.97,9.1,-.28,10,-.9,10.8,0],
    },true),
    ocean:motion(1.12,{
      ParamEyeLOpen:[1,.1,.07,.31,0,.46,.7,.56,1,1.12,1],
      ParamEyeROpen:[1,.13,.02,.33,0,.48,.62,.62,1,1.12,1],
      ParamAngleY:[0,.08,-3,.3,15,.52,7,.76,-2,1.12,0],
      ParamAngleZ:[0,.25,6,.6,3,1.12,0],
      ParamMouthForm:[0,.16,1,.56,.9,1.12,0],
      ParamEar:[0,.1,.85,.19,-.35,.3,1,.48,.25,.65,.7,1.12,0],
    }),
    pilot:motion(1.28,{
      ParamEyeLOpen:[1,.14,1,.25,.05,.39,1,1.28,1],
      ParamEyeROpen:[1,.12,1,.27,.12,.42,1,1.28,1],
      ParamAngleY:[0,.18,-11,.28,-8,.54,12,.87,5,1.28,0],
      ParamAngleZ:[0,.26,-5,.66,3,1.28,0],
      ParamMouthForm:[0,.23,.85,.6,1,.98,.54,1.28,0],
      ParamHairFront:[0,.18,.7,.42,-.68,.66,.35,.92,-.18,1.28,0],
    }),
    beacon:motion(1.55,{
      ParamBeaconLight:[0,.1,.9,.21,.33,.36,1,.72,.92,1.55,0],
      ParamWind:[0,.46,.8,.75,1,1.14,-.3,1.55,0],
    }),
    iris:motion(1.45,{
      ParamEyeLOpen:[1,.16,1,.26,.05,.47,0,.59,.85,.66,1,1.45,1],
      ParamEyeROpen:[1,.18,1,.29,.81,.49,.96,.57,1,1.45,1],
      ParamAngleY:[0,.24,8,.52,12,.84,4,1.45,0],
      ParamAngleZ:[0,.16,-3,.39,-6,.72,2.4,1.45,0],
      ParamMouthForm:[0,.25,.94,.74,.8,1.45,0],
      ParamEar:[0,.12,.9,.36,.33,.52,.76,.95,.27,1.45,0],
    }),
    "control-press":motion(.1,{ParamControlPress:[0,.034,.76,.07,1,.1,1]}),
    "control-release":motion(.32,{ParamControlPress:[1,.07,.2,.13,-.12,.23,.04,.32,0]}),
    "control-focus":motion(.32,{ParamControlLift:[0,.05,.75,.11,.9,.21,.16,.32,0]}),
  };

  // The built-in clips use only linear segments. No external files are executed or parsed.
  function at(name,time) {
    const {Meta,Curves}=clips[name], values={};
    let t=Meta.Loop ? time%Meta.Duration : Math.min(time,Meta.Duration);
    if(Meta.Loop && t<0)t+=Meta.Duration;
    for(const {Id,Segments:s} of Curves) {
      let i=3;
      while(i<s.length-2 && s[i]<t)i+=3;
      const f=Math.max(0,(t-s[i-3])/(s[i]-s[i-3]));
      values[Id]=f===1 ? s[i+1] : s[i-2]+(s[i+1]-s[i-2])*f;
    }
    return values;
  }
  return {clips,at,reactions:["ocean","pilot","beacon","iris"]};
})();
if(typeof module!=="undefined")module.exports=WardClips;
