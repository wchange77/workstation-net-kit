// No network adapter and no persisted roster: a fresh scenario creates fresh examples.
function FleetRehearsal(){
  "use strict";
  let scene, rows, code="";
  const row=(id,name,system,local=false)=>({id,name,local,platform:system==="windows"?"windows":"posix",
    system,access:local?"local":"paired",state:"ok",action:"",issues:0,reason:""});
  function start(next){
    scene=next;
    code="";
    rows=[row("one","Coast","windows",true),row("two","Studio · 02","linux"),
      row("three","Air · 03","darwin"),row("four","Atlas · 04","windows")];
    const peer=rows[1];
    Object.assign(peer,{state:"blocked",reason:"service",action:"start",ticket:"sample",issues:1});
    rows[3].access="read";
    if(scene==="failed")Object.assign(peer,{reason:"retry",action:"restore"});
    if(scene==="error")Object.assign(peer,{state:"offline",reason:"offline",action:"",ticket:null});
    if(scene==="damaged")Object.assign(peer,{reason:"snapshot",action:"",ticket:null});
    if(scene==="armed")Object.assign(peer,{state:"waiting",reason:"armed",action:"",ticket:null});
    if(scene==="setup")rows=[{...rows[0],state:"unconfigured",reason:"setup"}];
  }
  return async (op, body)=>{
    const next=document.getElementById("scenario").value || "local";
    if(scene!==next)start(next);
    const peer=rows.find(h=>h.id===body?.id);
    if(!op)return {hosts:rows.map(h=>({...h})),ttl:60,code,revision:"example",sampled_at:Math.floor(Date.now()/1000)};
    if(op==="repair"){
      if(!peer?.ticket || body.ticket!==peer.ticket)return {outcome:"stale"};
      Object.assign(peer,{state:"ok",action:"",reason:"",ticket:null,issues:0});
      return {outcome:"verified"};
    }
    if(op==="access"){code=body.enabled?"ab1020304050":"";return {code};}
    if(op==="pair" && peer){peer.access="paired";return {id:peer.id};}
    if(op==="add"){
      const id="demo"+rows.length;
      rows.push({...row(id,body.name,body.platform==="windows"?"windows":"linux"),access:body.code?"paired":"read"});
      return {id};
    }
    throw Error("invalid");
  };
}
