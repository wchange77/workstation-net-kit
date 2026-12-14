// Device status stays separate from the local verdict. The controller, not the browser,
// selects and verifies a repair. Only the reviewed device ID and one-use ticket go back.
const WardFleet = (() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const say = (zh, en) => document.documentElement.lang === "en" ? en : zh;
  const states = {
    ok:["正常","OK"], warning:["有提醒","Warning"], blocked:["有故障","Fault"],
    unconfigured:["未配置","Not set up"], waiting:["待确认","Pending"], offline:["未连接","Offline"],
    unknown:["未知","Unknown"], verified:["复查通过","Verified"],
  };
  const reasons = {
    check:["无法核对。请在这台设备上打开巡线台，检查本机配置。","Open Ward on this device to check its settings."],
    setup:["先在这台设备的配置向导中完成初始化。","Finish Setup on this device first."],
    armed:["仍在确认期内，请保留当前连接。这里不会抢先恢复或代为确认。","Keep the current connection. Waiting for independent confirmation."],
    snapshot:["无法核对原快照。保留当前连接，在本机检查恢复记录。","Snapshot cannot be verified. Keep your connection and check on the device."],
    service:["转发服务已停止。仅启动这台设备已有的 mihomo 服务，然后复查，不改配置。","Start the existing stopped mihomo service on this device and check again. No settings will change."],
    unmanaged:["转发未响应，但没有确认服务已停止。请先在这台设备检查服务和端口。","The proxy is unavailable, but we cannot confirm a stopped service. Check the device locally."],
    expired:["变更已超时。用这台设备自己的快照恢复网络与浏览器设置，然后读回核对。","The change expired. Restore this device’s network and browser settings from its snapshot, then verify."],
    retry:["此前恢复失败。只在这台设备上重试已核对的快照，并检查实际设置。","Rollback failed. Retry this device’s checked snapshot and read back the settings."],
    manual:["这类故障需要在出错的设备上查看「检查依据」，不会尝试重启或重写设置。","Review Checks on the affected device. No blind restart or rewrite."],
    offline:["无法连接。请检查设备是否开机、SSH 别名是否可用，以及对端是否安装了新版 WNK。","Check power, the paired SSH alias and the installation of WNK on the device."],
    verified:["已从设备读回结果。只核对本机状态，未实测公网出口。","Read-back passed. This checks local health, not public egress."],
  };
  const outcomes = {
    verified:["已修复，复查通过。","Recovered and verified."],
    incomplete:["已执行，但复查未通过。请检查这台设备。","Action ran, but checks did not pass."],
    failed:["操作未完成。请在目标设备查看服务或恢复记录。","Recovery failed. Check the device’s service or recovery log."],
    unconfirmed:["没有收到完整结果。请先重新检查，不要重复修复。","Result unknown. Recheck before taking another action."],
    stale:["设备、故障或授权已变化。请重新检查。","Device, fault or access changed. Recheck first."],
    changed:["记录已变化、重复或设备码不匹配。请重新检查。","Changed, duplicate or mismatched record. Recheck the list and pairing ID."],
    invalid:["请核对名称、SSH 别名和 12 位设备码。","Check the label, SSH alias and 12-digit pairing ID."],
    busy:["上一项操作还未结束，稍后请重新检查。","Another action is running. Check again shortly."],
    login:["会话已失效，请重新打开小窗。","This session expired. Reopen the widget."],
    unavailable:["无法核对设备。检查 SSH 配对、对端安装和本机设备清单。","Check SSH pairing, the peer’s WNK installation and your roster."],
    saved:["设备已连接。","Device linked."], enabled:["已允许配对，请核对本机设备码。","Pairing enabled. Check this device’s ID."],
    savedUnknown:["变更已保存，但读取新清单失败。请复查，不要重复提交。","Saved, but the new list is unavailable. Recheck instead of submitting again."],
    revoked:["已关闭协助，原设备码失效。","Assistance disabled. The previous ID is invalid."],
    reviewing:["正在重新检查所选设备，确认故障后才会修复。","Rechecking the selected device before recovery."],
    checking:["正在读取设备状态…","Checking devices…"], saving:["正在核对设备…","Verifying device…"],
  };
  const systems = {windows:"Windows", linux:"Linux", darwin:"macOS"};
  const labels = {
    "fleet-add":["＋ 添加","＋ Add"],"fleet-refresh":["一键连接","Connect"],"fleet-demo":["演练","Demo"],
    "copy-fleet-code":["复制设备码","Copy ID"],
    "name-label":["显示名称","Device label"],"ssh-label":["已配对的 SSH 别名","Known SSH alias"],
    "system-label":["目标系统","Remote platform"],"link-cancel":["取消","Cancel"],
    "fleet-repair":["一键修复","Repair"],"settings-heading":["允许其他设备协助本机","Allow help on this device"],
    "access-hint":["默认只读。开启后，已获本机 SSH 访问权的同一账户可通过 WNK 启动停止的服务或恢复受检快照。设备码只用于核对目标。","Read-only by default. Enable WNK recovery for the same account over existing SSH access. The ID confirms the target; it is not a password."],
    "link-hint":["两端先安装 WNK，用本机已确认过的 SSH 别名连接。这里不用输入密码。","Install WNK on both devices. Use an SSH alias you’ve already verified. No passwords here."],
    "code-hint":["在对端打开「设备 → 允许其他设备协助本机」，开启后填入显示的 12 位设备码。","Open Devices → Allow help on the peer. Enter the 12-digit ID it shows."],
  };

  function attach(session, refreshLocal) {
    const panel=$("view-fleet"), form=$("fleet-form"), list=$("fleet-list"), note=$("fleet-message");
    const style=$("btn-theme"), toolbar=style.parentElement, anchor=style.nextSibling;
    const demo=typeof FleetRehearsal==="function" ? FleetRehearsal() : null;
    let data, selected, pairId, receipt, pending=false, visit=0, deadline=0, expiry, notice="", subject="";
    const active=()=>!panel.hidden;
    const picked=()=>data?.hosts.find(h=>h.id===selected);
    const expired=()=>Date.now()>=deadline;
    const name=h=>h.local?say("这台设备","This device"):h.name;
    const label=h=>say(...(Object.hasOwn(states,h.state)?states[h.state]:states.unknown));
    const field=id=>$(id).value.trim();
    const set=(id,value)=>{if($(id).textContent!==value)$(id).textContent=value;};
    const rowNode=(tag,value)=>{const node=document.createElement(tag);node.textContent=value;return node;};
    $("fleet-demo").hidden=!demo;

    async function call(op,body) {
      if(demo)return demo(op,body);
      const controller=new AbortController(), {signal}=controller;
      const timeout=setTimeout(()=>controller.abort(), op==="repair"?65000:25000);
      try {
        const headers={"X-WNK-Token":await session(signal)};
        const options={cache:"no-store",headers,signal};
        if(body)Object.assign(options,{method:"POST",body:JSON.stringify(body),headers:{...headers,"Content-Type":"application/json"}});
        const response=await fetch("/api/fleet"+(op?"/"+op:""),options);
        const payload=await response.json();
        if(!response.ok || !payload.ok)throw Error(response.status===409?payload.error:
          response.status===403?"login":response.status===400?"invalid":"unavailable");
        return payload;
      } finally { clearTimeout(timeout); }
    }

    function cover() {
      if(!active())return;
      const hosts=data?.hosts || [];
      const alerts=hosts.filter(h=>!["ok","verified"].includes(h.state)).length;
      const ready=hosts.length-alerts;
      const stale=!!data && expired();
      set("ward-stamp",demo?say("设备 · 演练","Devices · Demo"):say("设备","Devices"));
      $("ward-stamp").className="stamp stamp-"+(!data?"muted":alerts||stale?"warn":"ok");
      set("ward-title",!data?say("设备巡检","Device check"):stale?say("请重新检查","Recheck needed"):
        alerts?say(alerts+" 台需要留意",alerts+(alerts===1?" needs":" need")+" attention"):say("设备检查通过","Checks passed"));
      set("ward-dialogue",!data?say("只检查已添加的设备。","Known devices only."):
        say(hosts.length+" 台设备 · "+ready+" 台通过",ready+" of "+hosts.length+" passed")+
        "  ·  "+new Date(data.sampled_at*1000).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",hour12:false}));
    }

    function drawDetail() {
      const host=picked(), stale=expired();
      $("fleet-detail").hidden=!host;
      $("fleet-repair").disabled=!host?.ticket || stale || pending || !form.hidden;
      const repairable=host?.ticket && !stale;
      const message=repairable?say("可修复","Ready to repair"):stale?say("请重新连接","Reconnect to check"):
        host?.state==="offline"?say("设备离线","Offline"):
        ["ok","verified"].includes(host?.state)?say("无需修复","No repair needed"):say("请查看设备提示","Check device details");
      set("fleet-target",host && !pending?name(host)+" · "+message:"");
      $("fleet-pair").hidden=!host || host.local || host.access==="paired";
      if(!host){set("fleet-selected","");set("fleet-explain","");return;}
      set("fleet-selected",name(host));
      const fallback=host.state==="warning"?say("有非阻断提醒，请在设备上查看。","Check warnings on the device."):
        host.state==="ok"?say("本机检查通过，未实测公网出口。","Local checks passed. Public egress not tested."):say(...reasons.check);
      let reason=Object.hasOwn(reasons,host.reason)?say(...reasons[host.reason]):fallback;
      if(host.access==="changed")reason=(["snapshot","armed"].includes(host.reason)?reason+" ":"")+
        say("设备码已变化或对方已关闭授权，请先重新配对。","The peer changed or revoked its ID. Pair again.");
      else if(host.access==="read" && ["service","retry","expired"].includes(host.reason))
        reason=say("此设备仅供查看。请在对端允许协助，再配对。","Read-only. Enable recovery on the peer and pair first.");
      if(stale && host.ticket)reason=say(...outcomes.stale);
      set("fleet-explain",reason);
      set("fleet-pair",host.access==="changed"?say("重新配对","Pair again"):say("配对以启用修复","Pair for repair"));
    }

    function draw() {
      cover();
      for(const [id,pair] of Object.entries(labels))set(id,say(...pair));
      set("fleet-heading",say("我的设备","My devices"));
      set("form-heading",pairId?say("配对设备","Pair device"):say("添加设备","Add device"));
      set("link-submit",pairId?say("核对并配对","Verify & pair"):say("验证并添加","Verify & add"));
      set("code-label",pairId?say("设备码","Device ID"):say("设备码 · 留空则只读","Device ID · optional for read-only"));
      set("fleet-access",data?.code?say("关闭协助","Revoke access"):say("开启协助","Enable access"));
      set("fleet-code",data?.code || "");
      $("copy-fleet-code").hidden=$("fleet-share").hidden=!data?.code;
      set("fleet-message",notice?(subject?subject+" · ":"")+say(...outcomes[notice]):"");
      note.dataset.outcome=notice;
      panel.setAttribute("aria-busy",String(pending));
      $("fleet-add").hidden=!form.hidden;
      $("fleet-keys").hidden=$("fleet-target").hidden=!form.hidden;
      for(const id of ["fleet-add","fleet-refresh","fleet-access","fleet-pair","link-cancel","link-submit"])
        $(id).disabled=pending || (!data && id!=="fleet-refresh");
      $("fleet-settings").hidden=!data;
      const focus=document.activeElement?.dataset?.device;
      const rows=[...(data?.hosts || [])].sort((a,b)=>Number(!!b.ticket)-Number(!!a.ticket));
      list.replaceChildren(...rows.map(h=>{
        const button=document.createElement("button");
        button.type="button";button.className="device-row";
        button.dataset.device=h.id;button.dataset.state=h.state;
        button.setAttribute("aria-pressed",String(h.id===selected));
        button.setAttribute("aria-controls","fleet-detail");
        button.disabled=pending;
        const title=rowNode("span",name(h)), os=systems[h.system] || "—";
        const access={local:say("本机","Local"),read:say("只读","Read-only"),paired:say("已配对","Paired"),changed:say("待核对","Check ID")};
        title.append(rowNode("small",os+" · "+(access[h.access] || access.read)));
        const signal=rowNode("i","");
        signal.setAttribute("aria-hidden","true");
        button.append(signal,title,rowNode("b",label(h)));
        button.onclick=()=>{
          selected=h.id;draw();
          if(rows.length>4)$("fleet-detail").scrollIntoView({block:"nearest"});
        };
        return button;
      }));
      drawDetail();
      if(focus)Array.from(list.children).find(b=>b.dataset.device===focus)?.focus({preventScroll:true});
    }

    function accept(value,prefer) {
      data=value;
      deadline=Date.now()+value.ttl*1000;
      clearTimeout(expiry);
      expiry=setTimeout(()=>{cover();drawDetail();},value.ttl*1000+25);
      selected=value.hosts.find(h=>h.id===prefer)?.id || value.hosts.find(h=>h.ticket)?.id ||
        value.hosts.find(h=>h.state!=="ok")?.id || value.hosts[0]?.id;
    }

    function endForm() {
      form.hidden=true;
      form.reset();
      pairId="";
      $("fleet-board").hidden=false;
    }

    async function act(op="",body,host) {
      if(pending)return;
      let saved=false;
      pending=true;
      const seq=visit;
      subject=host?name(host):"";
      notice=op==="repair"?"reviewing":op?"saving":"checking";
      draw();
      try {
        const result=await call(op,body);
        if(visit!==seq && op!=="repair")return;
        if(op==="repair"){
          notice=Object.hasOwn(outcomes,result.outcome)?result.outcome:"unconfirmed";
          if(notice==="verified")Object.assign(host,{state:"verified",reason:"verified"});
          host.ticket=null;
          if(host.local)refreshLocal();
        } else {
          if(op){saved=true;endForm();}
          const next=op?await call(""):result;
          if(visit!==seq)return;
          const stillUrgent=next.hosts.some(h=>h.id===selected && h.ticket);
          accept(next,result.id || (stillUrgent?selected:null));
          notice=!op?"":op==="access"?(body.enabled?"enabled":"revoked"):"saved";
          if(!op && receipt){[subject,notice]=receipt;receipt=null;}
        }
      } catch(error) {
        notice=op==="repair"?"unconfirmed":"unavailable";
        if(["login","invalid","changed","busy"].includes(error.message))notice=error.message;
        if(host)host.ticket=null;
        if(!op || saved){data=null;selected="";clearTimeout(expiry);}
        if(saved)notice="savedUnknown";
      } finally {
        pending=false;
        if(visit!==seq){
          if(host)receipt=[name(host),notice];
          if(active())act();
          return;
        }
        draw();
        if(active() && notice)note.focus({preventScroll:false});
      }
    }

    function edit(host) {
      if(pending || !data)return;
      pairId=host?.id || "";
      form.hidden=false;$("fleet-board").hidden=true;
      subject=notice="";
      for(const id of ["device-ssh","device-name"]){
        const input=$(id);
        input.parentElement.hidden=!!host;
        input.disabled=!!host;input.readOnly=!!demo;
      }
      $("device-code").required=!!host;
      $("device-code").readOnly=!!demo;
      $("device-system").value=host?.platform || "posix";
      if(demo) {
        $("device-name").value="Studio "+(data.hosts.length+1);
        $("device-ssh").value="studio-"+(data.hosts.length+1);
        $("device-code").value=host?"ab1020304050":"";
      }
      draw();
      $(host?"device-code":"device-name").focus();
    }

    async function review(title,question,op,body,host) {
      if(pending)return;
      const seq=visit;
      if(!(await WardControls.confirmIntent(title,(demo?say("仅演练，不会更改设备。\n","Rehearsal only.\n"):"")+question)))return;
      if(seq!==visit || !active())return;
      if(host && expired()){notice="stale";subject=name(host);draw();return;}
      return act(op,body,host);
    }
    $("fleet-refresh").onclick=()=>act();
    $("fleet-add").onclick=()=>edit();
    $("fleet-pair").onclick=()=>edit(picked());
    $("link-cancel").onclick=()=>{endForm();subject=notice="";draw();$("fleet-add").focus();};
    $("fleet-repair").onclick=()=>{
      const h=picked();
      if(!h?.ticket || expired() || !Object.hasOwn(reasons,h.reason))return;
      review(say("只修复这台","Repair this device"),name(h)+"\n"+say(...reasons[h.reason]),
        "repair",{id:h.id,ticket:h.ticket},h);
    };
    $("fleet-access").onclick=()=>{
      const enabled=!data.code;
      review($("fleet-access").textContent, enabled?$("access-hint").textContent:
        say("原设备码将失效。其他设备仍可读取状态，但不能再通过 WNK 修复本机。","The ID will be invalidated. Peers can check but not repair this device."),
        "access",{enabled,revision:data.revision});
    };
    form.onsubmit=event=>{
      event.preventDefault();
      if(pending || form.hidden)return;
      const body={platform:field("device-system"),code:field("device-code"),revision:data.revision};
      if(pairId)body.id=pairId;
      else Object.assign(body,{name:field("device-name"),ssh:field("device-ssh")});
      const what=pairId?name(picked()):body.name+" · "+body.ssh;
      review($("link-submit").textContent,what+"\n"+(body.code?say("核对目标后启用单机修复。","Verify the ID before enabling recovery."):
        say("只读连接，不开启修复。","Connect in read-only mode.")),pairId?"pair":"add",body);
    };
    return {cover,draw,enter(on) {
      ++visit;
      // One appearance control, one saved draft, regardless of the current surface.
      if(on)$("fleet-keys").append(style);
      else if(style.parentElement!==toolbar)toolbar.insertBefore(style,anchor);
      clearTimeout(expiry);
      endForm();data=null;selected=subject=notice="";
      if(on && !pending)act();
      else draw();
    }};
  }
  return {attach};
})();
