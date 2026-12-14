// Render a deformed Coast mesh. Neither renderer needs a server, an SDK or a second asset.
const WardPaint = (() => {
  "use strict";
  const tile = id => [(id % 2)*768, Math.floor(id/2)*512];

  function gpu(canvas, image) {
    const gl=canvas.getContext("webgl", {alpha:false, depth:false, antialias:false,
      powerPreference:"low-power", preserveDrawingBuffer:true});
    if (!gl) return null;
    const program=gl.createProgram();
    function shader(type,code) {
      const source=gl.createShader(type);
      gl.shaderSource(source,code);
      gl.compileShader(source);
      gl.attachShader(program,source);
      gl.deleteShader(source);
    }
    shader(gl.VERTEX_SHADER,`
      attribute vec2 position, uv;
      uniform vec2 origin;
      varying vec2 texcoord;
      void main(){
        gl_Position=vec4(position/vec2(384.0,-256.0)+vec2(-1.0,1.0),0.0,1.0);
        texcoord=(origin+clamp(uv,vec2(0.5),vec2(767.5,511.5)))/vec2(1536.0,1024.0);
      }`);
    shader(gl.FRAGMENT_SHADER,`
      precision mediump float;
      uniform sampler2D atlas;
      varying vec2 texcoord;
      void main(){gl_FragColor=texture2D(atlas,texcoord);}`);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program,gl.LINK_STATUS)) return null;
    gl.useProgram(program);
    const origin=gl.getUniformLocation(program,"origin");
    const texture=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,texture);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);
    function attribute(name) {
      const buffer=gl.createBuffer(), index=gl.getAttribLocation(program,name);
      gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
      gl.enableVertexAttribArray(index);
      gl.vertexAttribPointer(index,2,gl.FLOAT,false,0,0);
      return buffer;
    }
    const uv=attribute("uv"), position=attribute("position");
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,gl.createBuffer());
    let active;
    return (mesh,id)=>{
      if (active!==mesh) {
        active=mesh;
        gl.uniform2f(origin,...tile(id));
        gl.bindBuffer(gl.ARRAY_BUFFER,uv);
        gl.bufferData(gl.ARRAY_BUFFER,mesh.uv,gl.STATIC_DRAW);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,mesh.indices,gl.STATIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER,position);
        gl.bufferData(gl.ARRAY_BUFFER,mesh.xy.byteLength,gl.DYNAMIC_DRAW);
      }
      gl.bufferSubData(gl.ARRAY_BUFFER,0,mesh.xy);
      gl.drawElements(gl.TRIANGLES,mesh.indices.length,gl.UNSIGNED_SHORT,0);
    };
  }

  // No WebGL? Walk the very same mesh by scanline. Sample a single local tile,
  // not a screenshot. A hardware switch or context loss must not blank the UI.
  const prints = new Map();
  function pixelsFor(image,id) {
    if(!prints.has(id)) {
      const tmp=document.createElement("canvas");
      tmp.width=768; tmp.height=512;
      const reader=tmp.getContext("2d",{willReadFrequently:true});
      reader.drawImage(image,...tile(id),768,512,0,0,768,512);
      prints.set(id,new Uint32Array(reader.getImageData(0,0,768,512).data.buffer));
    }
    return prints.get(id);
  }
  function software(canvas,image,width=480) {
    const height=width*2/3;
    canvas.width=width; canvas.height=height;
    const ctx=canvas.getContext("2d",{alpha:false});
    const frame=ctx.createImageData(width,height);
    const out=new Uint32Array(frame.data.buffer);
    let active, pixels, cursor;
    const pixel=768/width;
    return (mesh,id)=>{
      const {columns,rows,uv,xy}=mesh;
      if (mesh!==active) {
        active=mesh;
        pixels=pixelsFor(image,id);
        cursor=new Uint16Array(columns);
      }
      cursor.fill(0);
      const stride=columns*2;
      let write=0;
      for(let row=0;row<height;row++){
        const y=(row+.5)*pixel;
        let x=pixel*.5, prev=0, sx=0, sy=y;
        for(let column=1;column<columns;column++){
          let top=cursor[column]*stride+column*2;
          while(cursor[column]<rows-2 && xy[top+stride+1]<y){
            cursor[column]++;
            top+=stride;
          }
          const v=(y-xy[top+1])/(xy[top+stride+1]-xy[top+1]);
          const right=xy[top]+v*(xy[top+stride]-xy[top]);
          const tx=uv[top], ty=uv[top+1]+v*(uv[top+stride+1]-uv[top+1]);
          const dx=(tx-sx)/(right-prev), dy=(ty-sy)/(right-prev);
          for(;x<right;x+=pixel){
            const u=Math.max(0,Math.min(766.99,sx+(x-prev)*dx-.5));
            const w=Math.max(0,Math.min(510.99,sy+(x-prev)*dy-.5));
            const i=(w|0)*768+(u|0);
            const fx=(u-(u|0))*256|0, fy=(w-(w|0))*256|0;
            out[write++]=mix(mix(pixels[i],pixels[i+1],fx),mix(pixels[i+768],pixels[i+769],fx),fy);
          }
          sx=tx; sy=ty; prev=right;
        }
      }
      ctx.putImageData(frame,0,0);
    };
  }

  // Interpolate two color channels in parallel. Alpha is opaque in the source.
  function mix(a,b,f) {
    const rb=(((a&0xff00ff)*(256-f)+(b&0xff00ff)*f)>>>8)&0xff00ff;
    const g=(((a&0xff00)*(256-f)+(b&0xff00)*f)>>>8)&0xff00;
    return 0xff000000|rb|g;
  }

  function attach(stage,image) {
    const canvas=document.createElement("canvas");
    canvas.width=768; canvas.height=512;
    let draw;
    try { draw=gpu(canvas,image); } catch { /* use the same art in software */ }
    if (!draw) {
      const replacement=document.createElement("canvas");
      const paint=software(replacement,image);
      stage.replaceChildren(replacement);
      stage.dataset.renderer="software";
      return paint;
    }
    stage.replaceChildren(canvas);
    stage.dataset.renderer="webgl";
    canvas.addEventListener("webglcontextlost",()=>{
      if (!canvas.isConnected) return;
      const next=document.createElement("canvas");
      draw=software(next,image);
      stage.replaceChildren(next);
      stage.dataset.renderer="software";
    },{once:true});
    return (m,id)=>draw(m,id);
  }
  return {attach,software};
})();
