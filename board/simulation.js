// Browser-only simulator. No server, persistence, API credentials or network calls.
const table=new Map(rows.map(r=>[r.id,{source:r.text,fields:null,writes:0}]));
const approvals=new Map();
let sequence=0;
const columns=[...labels,"状态","缺失信息","追问话术"];
function snapshot(r,values){
  const d=decision(r,values);
  if(d.error)throw Error();
  const missing=labels.filter((_,i)=>!values[i]);
  return [...values.map((v,i)=>!v?null:i===2?Number(v):v),d.status,
    d.status==="需人工"&&missing.length===5?null:missing.join("、")||null,
    d.status==="可排期"?null:d.text];
}
async function request(path,data){
  if(path==="/confirm"){
    const r=rows.find(row=>row.id===data.id);
    if(!r||r.locked)throw Error();
    const ticket=++sequence;
    approvals.set(r.id,{ticket,source:r.text,expected:snapshot(r,data.values)});
    return {ticket};
  }
  if(path==="/revoke"){
    if(approvals.get(data.id)?.ticket===data.ticket)approvals.delete(data.id);
    return {};
  }
  const entries=Object.entries(data.tickets);
  if(path!=="/submit"||!entries.length||entries.some(([id,t])=>!approvals.has(id)||approvals.get(id).ticket!==t))throw Error();
  const result={};
  for(const [id] of entries){
    const row=table.get(id),{source,expected}=approvals.get(id);
    const fault=id===entries.at(-1)[0]?data.fault:"";
    if(fault==="stale")row.source+=" 变更：交付日暂缓，等新通知。";
    if(row.source!==source){
      result[id]={state:"stop",detail:"原文已变，旧确认失效，未写入。请重新预审。",source:row.source};
      approvals.delete(id);
      continue;
    }
    const existing=row.fields!==null;
    if(!existing&&fault!=="partial"){
      row.fields=expected.slice();
      row.writes++;
      if(fault==="mismatch")row.fields[2]=(row.fields[2]||0)+1;
    }
    // Read the stored copy independently of the simulated acknowledgement.
    const actual=table.get(id).fields;
    const diffs=actual?columns.filter((_,i)=>actual[i]!==expected[i]):[];
    const receipt={expected,actual,writes:row.writes};
    if(!actual)result[id]={...receipt,state:"retry",detail:"写入失败，回读仍为空。可重查补写。"};
    else if(diffs.length)result[id]={...receipt,state:"stop",detail:"接口报成功，但回读不一致 · "+diffs.join("、")+"。停止覆盖。"};
    else result[id]={...receipt,state:"ok",detail:existing?"已一致，跳过写入":fault==="timeout"?"回执超时，回读一致，无需重发":"回读一致 · 8 项相符"};
  }
  return result;
}
function receiptHTML(out){
  if(out.source)return `<p>模拟表新原文 · ${esc(out.source)}</p>`;
  return `<details ${out.state==="stop"?"open":""}><summary>预期与实读 · 已写入 ${out.writes} 次</summary>
    <table><thead><tr><th>字段</th><th>预期</th><th>实读</th></tr></thead><tbody>${
      columns.map((col,i)=>`<tr class="${out.expected[i]!==out.actual?.[i]?"warn":""}"><th>${col}</th><td>${esc(out.expected[i]??"—")}</td><td>${esc(out.actual?.[i]??"—")}</td></tr>`).join("")
    }</tbody></table></details>`;
}
function guide(r){
  const next=rows.find(x=>x.id==="DEMO-04"&&!x.reviewed&&!x.locked);
  let action=$("guide");
  if(!action){
    action=document.createElement("button");
    action.id="guide";action.className="link";
    $("confirm").before(action);
  }
  action.hidden=!r.ticket||!!r.locked;
  const more=r.id==="DEMO-14"&&next&&selected().length===1;
  action.textContent=more?"再核对 DEMO-04 →":"预览写回 →";
  action.onclick=()=>{
    if(!more)return $("submit").click();
    current=next;filter="全部";pending=false;$("search").value="";
    draw(true);$("detail").scrollIntoView({block:"start"});
  };
  if(r.outcome)$("receipt").insertAdjacentHTML("beforeend",receiptHTML(r.outcome));
}
function setupPublic(){
  document.body.classList.add("public");
  const toggle=document.createElement("button");
  toggle.id="toggleQueue";toggle.setAttribute("aria-expanded","false");
  toggle.textContent="展开队列 · 搜索 20 条需求";
  const aside=document.querySelector("aside");
  aside.before(toggle);
  toggle.onclick=()=>{
    const open=aside.classList.toggle("expanded");
    toggle.textContent=open?"收起需求队列":"展开队列 · 搜索 20 条需求";
    toggle.setAttribute("aria-expanded",String(open));
    if(open)draw(true);
  };
  $("source").textContent="20 条虚构需求 · DeepSeek 两轮历史输出 · 8 条字段有差异";
  document.querySelector("footer").innerHTML='仅本页模拟，刷新清空全部操作　<a href="https://github.com/jieshulei/feishu-design-brief-review" target="_blank" rel="noopener noreferrer">项目与测试证据 ↗</a>';
  $("help").onclick=()=>panel(`<h2>用两条需求试一次</h2>
    <p>① DEMO-14 原文有「电商详情页」。点复跑的「未提取」观察多余追问，再选首轮正确渠道并确认。</p>
    <p>② 点「再核对 DEMO-04」，选择复跑的「App 消息中心」并确认。改动已确认值会撤销本条确认。</p>
    <p>③ 预览写回，选择「最后一条写入失败」。提交后展开实读对照，只补写仍为空的那条。也可模拟原文更新、回执超时或回读不一致。</p>
    <h3>演示边界</h3><p>输入是虚构需求，候选来自两轮已保存的 deepseek-flash 输出。状态与追问由当前复核值重新计算。所有读写都在本页模拟，不连接飞书或模型。历史测试企业验证属于旧流程。</p>
    <p>CSV 包含全部行，仅供交接。刷新会清空模拟表。</p>`);
  $("restart").onclick=()=>{
    panel('<h2>重置整个演示？</h2><p>将清空本页所有修改、确认和模拟写入。</p><button id="restartYes" class="primary">清空并重来</button>');
    $("restartYes").onclick=()=>{window.scrollTo(0,0);location.reload();};
  };
}
