const selected=()=>rows.filter(r=>r.reviewed&&r.ticket&&!dirty(r)&&!r.locked);
const target=batch.demo?"模拟表":"飞书";
const strip=document.createElement("div");
strip.className="transfer";
strip.innerHTML=`<div><strong>${batch.browser?"浏览器模拟 · 不连接飞书或模型":batch.demo?"本机模拟 · 不连接飞书":"联机模式 · 提交会更新飞书"}</strong>
  <p id="tip"></p></div><div class="actions">${batch.browser?'<button id="restart">重置演示</button>':""}<button class="primary" id="submit"></button></div>`;
document.querySelector(".layout").before(strip);
document.querySelector("footer").textContent="本机单人复核 · 刷新清空页面选择 · 不发送群消息";
$("help").onclick=()=>panel(`<h2>从原文到写回</h2>
<p>逐条核对原文和五项提取结果，未给出的值留空。原文线索只做提醒。确认后如再修改，本条必须重新确认。</p>
<p>点击“写入${target}”预览清单，提交后检查回读结果。已一致的跳过，原文或目标字段冲突则停止。回读失败时可重查。</p>
<p>CSV 用于交接，包含未复核行，不能用于提交。刷新会丢失页面选择，关闭终端结束服务。${batch.demo?"模拟表在服务结束后清空。":"已经写入飞书的结果会保留。"}</p>`);
function updateSubmit(){
  const n=selected().length, done=rows.filter(r=>r.outcome?.state==="ok").length;
  $("submit").disabled=!n;
  $("submit").textContent=(selected().some(r=>r.outcome?.state==="retry")?"重查与补写":"写入"+target)+" · "+n;
  $("tip").textContent=done||n?`已核对写入 ${done} 条，待提交 ${n} 条。仅提交已确认值。`:
    batch.browser?"先确认 DEMO-14 的渠道，再核对 DEMO-04，试一次部分失败。":
    batch.demo?"先核对数量，修正后确认，再试一次写回。":"请逐条确认，再预览本批写入内容。";
}
function revoke(r){
  request("/revoke",{id:r.id,ticket:r.ticket}).catch(()=>say("撤销未送达，请关闭本机服务并重开"));
}
$("submit").onclick=()=>{
  const list=selected();
  if(batch.browser)list.sort((a,b)=>a.ticket-b.ticket);
  if(!list.length)return;
  panel(`<h2>核对将写入${target}的 ${list.length} 条</h2>
    ${list.map(r=>`<p><strong>${esc(r.id)} · ${r.status}</strong><br>${r.saved.map((v,i)=>labels[i]+" "+esc(v||"—")).join(" · ")}
    ${r.status==="可排期"?"":"<br>"+esc(decision(r,r.saved).text)}</p>`).join("")}
    ${batch.browser?`<label for="fault">模拟情景 · 作用于最后一条 ${esc(list.at(-1).id)}</label>
      <select id="fault"><option value="">正常写入</option><option value="partial">最后一条写入失败</option>
      <option value="stale">提交前原文更新</option><option value="timeout">写入成功，回执超时</option>
      <option value="mismatch">回执成功，实读数量不符</option></select>`:batch.demo?'<label><input id="partial" type="checkbox"> 模拟最后一条写入失败</label>':""}
    <div class="tools"><button id="send" class="primary">提交到${target}并回读</button></div>`);
  $("send").onclick=async()=>{
    $("send").disabled=true;
    const tickets=Object.fromEntries(list.map(r=>[r.id,r.ticket]));
    const partial=!!$("partial")?.checked;
    const fault=$("fault")?.value;
    document.querySelector("dialog").close();
    try{
      const result=await request("/submit",{tickets,partial,fault});
      for(const r of list){
        r.outcome=result[r.id];r.locked=r.outcome.state!=="retry";
        if(r.outcome.state==="stop")r.reviewed=false;
      }
      draw();
      const retry=batch.browser&&list.filter(r=>r.outcome.state==="retry").length;
      panel(`<h2>写回核对 · ${target}</h2>`+list.map(r=>`<div class="result ${r.outcome.state}"><p><strong>${esc(r.id)}</strong>　${esc(r.outcome.detail)}</p>${batch.browser?receiptHTML(r.outcome):""}</div>`).join("")+
        (retry?`<div class="tools"><button class="primary" id="retry">重查与补写 · ${retry}</button></div>`:""));
      if(retry)$("retry").onclick=()=>{document.querySelector("dialog").close();$("submit").click();};
    }catch{say("提交结果未知，请检查本机服务并重查");}
  };
};

if(batch.browser)setupPublic();
