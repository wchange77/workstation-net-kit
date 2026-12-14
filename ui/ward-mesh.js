// Coast's four original 768 × 512 prints. Coordinates stay in artwork space.
// The rig is shared by the WebGL and software renderers and never observes user data.
const WardMesh = (() => {
  "use strict";
  const motions=typeof module!=="undefined" ? require("./ward-clips.js") : WardClips;
  const scene = ({avatar,layout,theme}) => avatar==="none" ? 2 : avatar==="operator" ? 1 :
    layout==="focus" || theme==="iris" ? 3 : 0;
  // Upper lid (below the lash) and lower lid at each x. Preserve each asymmetric eye.
  const eyes = [
    [
      [[401,210,210],[404,191,216],[407,181,217],[411,176,218],[416,174,216],[422,175,211],[427,180,205],[432,190,200],[435,197,197]],
      [[482,191,191],[487,182,191],[490,164,190],[494,155,190],[501,150,190],[510,147,188],[521,146,186],[531,147,182],[541,150,178],[550,155,172],[557,159,163],[566,158,158]],
    ], [
      [[425,164,164],[429,157,171],[433,155,173],[437,154,171],[442,155,166],[447,159,159]],
      [[471,137,137],[475,132,142],[479,131,150],[486,130,148],[494,130,145],[502,131,142],[509,133,137],[516,134,134]],
    ], [], [
      [[414,148,148],[419,139,150],[424,130,150],[430,125,150],[436,122,148],[443,120,143],[450,120,140],[454,123,136],[457,129,129]],
      [[497,157,157],[505,150,160],[514,137,163],[524,132,165],[534,130,168],[546,131,170],[556,136,170],[568,148,166],[577,159,164],[582,165,165]],
    ],
  ];
  const faces = [[535,183,228,211],[538,157,151,169],null,[524,163,200,200]];
  const clamp = x => Math.max(0,Math.min(1,x));
  const smooth = t => t*t*(3-2*t);
  const bell = t => Math.exp(-t*t);
  const pulse = (time,center,width) => bell((time-center)/width);

  // Idle motion and input are independent. A tap never pretends a check has run.
  function sample(id,time,{x=0,y=0,pet=0,alert=0,press=0,reaction={}}={}) {
    const t=time+id*1.71;
    const idle=motions.at("idle",t);
    const left=Math.min(idle.ParamEyeLOpen,reaction.ParamEyeLOpen ?? 1);
    const right=Math.min(idle.ParamEyeROpen,reaction.ParamEyeROpen ?? 1);
    const breath=Math.sin((idle.ParamBreath-.5)*Math.PI);
    const gazeX=Math.tanh(x*1.3 + idle.ParamEyeBallX);
    const gazeY=Math.tanh(y*1.3 - idle.ParamEyeBallY);
    const breeze=t*1.85+.35*Math.sin(t*.87);
    const wind=id===2 ? 1+(reaction.ParamWind || 0)*.45 : 1+pet*.65;
    return {
      gazeX,gazeY,blink:1-left,wink:left-right,breath,
      turnX:gazeX*10+idle.ParamAngleX*.55,
      turnY:gazeY*7-2.6*breath-(reaction.ParamAngleY || 0)*.5+alert*2.3+press*3,
      tilt:gazeX*.037+.009*Math.sin(t*1.46)+(reaction.ParamAngleZ || 0)*.009,
      lift:pet*2.25+press*.65,
      twitch:(reaction.ParamEar || 0)*6 + 5.4*pulse((t+1.7)%6.7,4.2,.16) - alert*1.6,
      wave:wind*Math.sin(breeze)+.32*(reaction.ParamHairFront ?? idle.ParamHairFront), cross:wind*Math.cos(breeze),
      shine:.5+.5*Math.sin(t*2.2),
    };
  }

  function axis(length, start, end, density) {
    const values=new Set();
    for(let i=0;i<=length;i+=16)values.add(i);
    for(let i=start;i<end;i+=density)values.add(i);
    return [...values].sort((a,b)=>a-b);
  }

  // Control weights are sampled once. The geometry is dense only around eyes.
  function create(id) {
    const face=faces[id], human=id===1;
    const xs=face ? axis(768,human?420:396,human?522:588,2) : axis(768,0,0,1);
    const ys=face ? axis(512,id===0?128:106,id===0?230:188,2) : axis(512,0,0,1);
    const columns=xs.length, rows=ys.length, count=columns*rows;
    const uv=new Float32Array(count*2), xy=new Float32Array(count*2);
    const indices=new Uint16Array((columns-1)*(rows-1)*6);
    const head=new Float32Array(count), chest=head.slice(), sway=head.slice(), curl=head.slice();
    const iris=head.slice(), lids=head.slice(), tip=head.slice(), smile=head.slice(), edge=head.slice();
    const otherEye=new Uint8Array(count);
    let n=0,k=0;
    for(const y of ys) for(const x of xs) {
      uv[n*2]=x; uv[n*2+1]=y;
      if(x<768 && y<512){
        const b=n+columns;
        indices[k++]=n; indices[k++]=n+1; indices[k++]=b;
        indices[k++]=b; indices[k++]=n+1; indices[k++]=b+1;
      }
      const mask=(cx,cy,w,h)=>smooth(clamp((1-((x-cx)/w)**2-((y-cy)/h)**2)*1.6));
      edge[n]=smooth(clamp(Math.min(x,768-x,y,512-y)/54));
      let flow=0, phase=0;
      if(face) {
        head[n]=mask(...face);
        chest[n]=mask(550,390,300,220);
        if(human) {
          // Bangs, ponytail and jacket move at different phases from the face.
          flow=mask(362,203,76,143)*4.3 + mask(713,208,86,123)*7 + mask(691,402,117,75)*3;
          phase=y*.021+x*.009;
          tip[n]=mask(674,81,87,88);
          smile[n]=mask(484,202,27,19);
        } else {
          flow=mask(686,353,150,101)*6 + mask(361,240,68,110)*2.2;
          phase=x*.018+y*.011;
          tip[n]=id===0 ? mask(399,72,66,79)-mask(591,52,73,84) :
            mask(481,49,57,75)-mask(671,88,91,85);
          smile[n]=id===0 ? mask(477,237,27,21) : mask(474,192,25,21);
        }
        // Hair or scarf weights must not shear the eyelids as they meet.
        const facePlate=human ? mask(478,149,96,69) : id===0 ?
          mask(480,177,189,96) : mask(493,144,160,70);
        head[n]+=(1-head[n])*facePlate;
        flow*=1-facePlate;
        chest[n]*=1-facePlate;
        tip[n]*=1-facePlate;
        for(const eye of eyes[id]){
          if(x<eye[0][0] || x>eye[eye.length-1][0])continue;
          let j=1;
          while(eye[j][0]<x)++j;
          const a=eye[j-1], b=eye[j], f=(x-a[0])/(b[0]-a[0]);
          const top=a[1]+f*(b[1]-a[1]), bottom=a[2]+f*(b[2]-a[2]);
          const height=bottom-top;
          if(height<=0)continue;
          if(eye===eyes[id][1])otherEye[n]=1;
          const h=clamp((y-top)/height);
          const u=(x-eye[0][0])/(eye[eye.length-1][0]-eye[0][0]);
          const close=top+height*(.70-.10*Math.sin(Math.PI*u));
          const falloff=y<top ? smooth(clamp(1-(top-y)/(human?13:24))) :
            y>bottom ? smooth(clamp(1-(y-bottom)/(human?8:11))) : 1;
          lids[n]=(close-Math.max(top,Math.min(bottom,y)))*falloff*.985;
          iris[n]=Math.sin(Math.PI*h)*Math.sin(Math.PI*u)**2*Math.min(height*.13,human?2.6:5.4);
        }
      } else {
        // The character-free setting is a landscape rig: clouds, water and grass.
        head[n]=mask(240,89,380,127)*.33;
        chest[n]=mask(492,433,365,152)*.28;
        flow=mask(195,286,270,60)*2.4+mask(500,467,332,169)*5.8;
        phase=x*.023+y*.066;
      }
      sway[n]=flow*Math.cos(phase);
      curl[n]=flow*Math.sin(phase);
      n++;
    }

    function pose(p) {
      for(let i=0;i<count;i++){
        const x=uv[i*2], y=uv[i*2+1];
        const blink=p.blink+otherEye[i]*p.wink;
        const shift=iris[i]*(1-blink);
        const dx=p.gazeX*shift, dy=lids[i]*blink+p.gazeY*shift*.55;
        const turn=head[i]*p.tilt;
        const breeze=sway[i]*p.wave+curl[i]*p.cross;
        xy[i*2]=x+edge[i]*(dx + head[i]*p.turnX - turn*(y+dy-190)
          + .7*breeze + tip[i]*p.twitch + smile[i]*p.lift*.4);
        xy[i*2+1]=y+edge[i]*(dy + head[i]*p.turnY + turn*(x+dx-530)
          - chest[i]*p.breath*3.1 + breeze*(human ? .45 : .80) - tip[i]*p.twitch*.56 - smile[i]*p.lift);
      }
      return xy;
    }
    return {uv,xy,indices,columns,rows,pose};
  }
  return {create,sample,scene};
})();
if(typeof module!=="undefined")module.exports=WardMesh;
