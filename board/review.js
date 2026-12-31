"use strict";
const $ = id=>document.getElementById(id);
const batch=JSON.parse($("batch").textContent);
const {rows,models,labels}=batch, dual=models.length>1;
const interactive=batch.browser||batch.session;
const statuses=["可排期","需补充","需人工"];
const clean=v=>String(v??"").trim();
const esc=v=>String(v??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const diff=r=>dual&&r.runs[0].values.some((v,i)=>v!==r.runs[1].values[i]);
const changed=r=>dual&&r.runs[0].status!==r.runs[1].status;
const title=r=>r.runs[0].values[0]||r.text.slice(0,16)||"无描述";
for(const r of rows){
  r.original=r.runs[0].values.map(clean);
  r.saved=[...r.original];r.draft=[...r.original];
  r.status=r.runs[0].status;r.reviewed=false;
}
const dirty=r=>r.saved.some((v,i)=>v!==r.draft[i]);
let current=rows.find(changed)||rows.find(diff)||rows[0],filter="全部",pending=false,timer;
function say(msg){
  $("toast").textContent=msg;
  clearTimeout(timer);timer=setTimeout(()=>$("toast").textContent="",3000);
}
function badge(status){
  return `<span class="badge b${statuses.indexOf(status)}">${esc(status)}</span>`;
}
function matches(r,t){
  return t==="全部"||(t==="有差异"?diff(r):r.status===t);
}
function filtered(){
  const q=$("search").value.trim().toLowerCase();
  return rows.filter(r=>matches(r,filter)&&(!pending||!r.reviewed)&&[r.id,r.text,...r.saved].join(" ").toLowerCase().includes(q))
    .sort((a,b)=>Number(changed(b))-Number(changed(a)));
}
function queue(){
  if(interactive)updateSubmit();
  const done=rows.filter(r=>r.reviewed).length;
  $("progress").innerHTML=`已复核 <b>${done} / ${rows.length}</b>`;
  document.querySelector(".track i").style.width=(100*done/rows.length)+"%";
  $("pending").setAttribute("aria-pressed",pending);
  $("tabs").innerHTML=["全部",...(dual?["有差异"]:[]),...statuses].map(t=>
    `<button class="tab ${t===filter?"active":""}" data-tab="${t}">${t} ${rows.filter(r=>matches(r,t)&&(!pending||!r.reviewed)).length}</button>`).join("");
  $("queue").innerHTML=filtered().map(r=>`<button class="item ${current===r?"selected":""}" data-index="${rows.indexOf(r)}" aria-pressed="${r===current}">
    <div class="rowtop"><span class="num">${esc(r.id)}${r.locked?(r.outcome.state==="ok"?" ✓ 已核对":" · 已停止"):dirty(r)?" •":r.reviewed?" ✓":""}</span>${badge(r.status)}</div>
    <strong>${esc(title(r))}${diff(r)?`<span class="flag">${changed(r)?"状态变化":"字段差异"}</span>`:""}</strong>
    <span class="excerpt">${esc(r.text)}</span></button>`).join("")||'<div class="empty">没有匹配的需求</div>';
}
function validDay(day){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||day.startsWith("0000"))return false;
  const date=new Date(day+"T00:00:00Z");
  return !isNaN(date)&&date.toISOString().startsWith(day+"T");
}
function issue(r,values){
  const [material,size,qty,day,channel]=values;
  if(!r.text.trim()||!validDay(r.day))return "缺少有效提交日或原文，请先修正来源";
  if(material.length>120||channel.length>120)return "物料或渠道最多 120 字";
  if(size&&!/^[1-9]\d*x[1-9]\d*$/.test(size))return "尺寸请填写正整数宽高，例如 1080x1920";
  if(qty&&(!/^[1-9]\d*$/.test(qty)||!Number.isSafeInteger(Number(qty))))return "数量应为有效正整数";
  if(day&&!validDay(day))return "截止日期无效，请按 YYYY-MM-DD 填写真实日期";
  if(day&&day<r.day)return "截止日期不能早于提交日";
  return "";
}
function decision(r,values){
  const error=issue(r,values),missing=labels.filter((_,i)=>!values[i]);
  const original=r.original.every((v,i)=>v===values[i]);
  if(error||(missing.length&&r.runs[0].status==="需人工"))
    return {status:"需人工",text:error||r.runs[0].ask||"请人工核实原始需求。",error};
  if(missing.length){
    const text=interactive?"请补充"+missing.join("、")+"。":original&&r.runs[0].ask||`请补充「${values[0]||r.id}」的${missing.join("、")}，以便安排设计。`;
    return {status:"需补充",text,error};
  }
  return {status:"可排期",text:"五个字段已齐全。请核对版位、规格与交付日期后再确认。",error};
}
function preview(){
  const d=decision(current,current.draft);
  $("detail").querySelector(".title>.badge").outerHTML=badge(d.status);
  $("verdict").innerHTML=`<h3>${badge(d.status)}　${d.status==="需补充"?"追问建议":d.status==="需人工"?"人工跟进":"预审建议"}</h3><p>${esc(d.text)}</p>`;
  $("ask").hidden=d.status!=="需补充";
  if(interactive){
    const notes=Object.entries(current.hints).filter(([i,value])=>current.draft[i]!==value);
    $("clues").innerHTML=notes.map(([i,v])=>`<div class="hint warn">核对${labels[i]} · ${v?"原文线索 "+esc(v):"原文可能未定，勿任选一项"}，请按语境判断。</div>`).join("");
    $("receipt").textContent=current.outcome?.detail||"";
    if(current.locked){
      document.querySelectorAll("#detail input,#detail .choice,#reset").forEach(el=>el.disabled=true);
    }
  }
  if(batch.browser)guide(current);
  $("confirm").disabled=!!d.error||!!current.locked||!!(interactive&&current.ticket);
  $("confirm").textContent=current.locked?"已结束":current.ticket?"已确认":d.status==="需人工"?"确认转人工":d.status==="需补充"?"确认待补充":"确认可排期";
  $("saveState").textContent=current.locked?current.outcome.state==="ok"?"回读一致":"已停止":dirty(current)?"未确认修改":current.reviewed?"已复核":"待复核";
}
function detail(){
  const r=current;
  if(!r){
    $("detail").innerHTML='<div class="empty">当前筛选下没有需求。<br><br><button id="clear">查看全部</button></div>';
    return;
  }
  const [a,b]=r.runs;
  const hits=a.values.flatMap((v,i)=>b&&v!==b.values[i]?[v,b.values[i]]:[]).map(clean).filter(s=>s&&r.text.includes(s)).sort((x,y)=>y.length-x.length);
  const pos=hits.length?r.text.indexOf(hits[0]):-1;
  const marked=pos<0?esc(r.text):esc(r.text.slice(0,pos))+"<mark>"+esc(hits[0])+"</mark>"+esc(r.text.slice(pos+hits[0].length));
  let hint="";
  if(changed(r))hint=`两轮判定不一致 · 首轮${a.status}，复跑${b.status}。请以需求原文为准。`;
  else if(diff(r))hint="两轮提取的字段有差异，请核对蓝色候选值。";
  const errors=r.runs.flatMap((s,i)=>s.errors.length?[`${i?"复跑":"首轮"}${s.status==="需人工"?"校验未通过":"重试前提示"} · ${s.errors.at(-1)}`]:[]);
  $("detail").innerHTML=`
  <div class="title"><div><h2>${esc(title(r))}</h2><div class="meta"><span class="num">${esc(r.id)}</span>提交于 ${esc(r.day)} <span id="saveState"></span></div></div>${badge(r.status)}</div>
  <div class="quote"><small>需求原文</small><p>${marked}</p>${hint?`<div class="hint">${hint}</div>`:""}
  ${errors.map(e=>`<div class="hint warn">${esc(e)}</div>`).join("")}</div>
  <div class="rowtop"><h3>字段核对</h3><span class="desc">${dual?"点击蓝色候选值采用 · 默认保留首轮":"按原文修正右侧字段"}</span></div>
  <div class="grid head ${dual?"":"single"}"><div>字段</div><div>首轮提取</div>${dual?"<div>复跑提取</div>":""}<div>人工复核值</div></div>
  ${labels.map((label,i)=>({label,i})).sort((a,b)=>Number(dual&&r.runs[0].values[b.i]!==r.runs[1].values[b.i])-Number(dual&&r.runs[0].values[a.i]!==r.runs[1].values[a.i])).map(({label,i})=>`<div class="grid ${dual?"":"single"}"><label for="f${i}">${label}</label>
    ${r.runs.map((s,n)=>{
      const value=clean(s.values[i]);
      const display=value?esc(value):'<span class="missing">未提取</span>';
      return `<div><small>${n?"复跑":"首轮"}</small>${dual&&a.values[i]!==b.values[i]?`<button class="choice" data-field="${i}" data-run="${n}">${display}</button>`:display}</div>`;
    }).join("")}
    <input id="f${i}" data-edit="${i}" class="${r.draft[i]?"":"blank"}" value="${esc(r.draft[i])}" placeholder="${["补充物料","宽 x 高","正整数","YYYY-MM-DD","补充渠道"][i]}"></div>`).join("")}
  <div id="clues"></div><div id="receipt" role="status"></div>
  <div class="review"><div id="verdict" aria-live="polite"></div><button id="ask" class="link">复制追问</button></div>
  <div class="tools"><button id="reset">还原本条</button><button id="next">下一条</button><button id="confirm" class="primary"></button></div>`;
  preview();
}
function draw(reveal=false){
  queue();detail();
  if(reveal){
    const active=document.querySelector(".selected"),box=$("queue");
    if(active){
      const a=active.getBoundingClientRect(),b=box.getBoundingClientRect();
      if(box.scrollWidth>box.clientWidth+2)box.scrollLeft+=a.left-b.left;
      else if(a.bottom>b.bottom||a.top<b.top)box.scrollTop+=a.top-b.top;
    }
  }
}
function refresh(){
  const list=filtered();
  if(!list.includes(current))current=list[0];
  draw(true);
}
function edit(i,value){
  let v=clean(value);
  if(i===1)v=v.replace(/\s*[×Xx*]\s*/g,"x");
  if(interactive&&v!==current.draft[i]&&current.ticket){
    revoke(current);
    current.ticket=null;current.reviewed=false;current.outcome=null;
    current.status=current.runs[0].status;current.saved=[...current.original];queue();
  }
  current.draft[i]=v;
  $("f"+i).classList.toggle("blank",!v);
  preview();
}
function panel(html){
  $("panel").innerHTML=html;
  document.querySelector("dialog").showModal();
}
async function copy(t){
  try{await navigator.clipboard.writeText(t);say("已复制");}
  catch{
    panel(`<h2>手动复制</h2><textarea id="manual" readonly>${esc(t)}</textarea>`);
    $("manual").select();
  }
}
function summary(){
  const saved=rows.filter(r=>r.reviewed);
  const lines=statuses.map(s=>`${s} ${saved.filter(r=>r.status===s).length} 条`);
  const follow=saved.filter(r=>r.status==="需补充").map(r=>`${r.id} · ${decision(r,r.saved).text}`);
  const rest=saved.filter(r=>r.status==="需人工").map(r=>r.id);
  const text=[`设计需求复核 · 已确认 ${saved.length}/${rows.length}`,lines.join("，"),...follow,
    ...(rest.length?["请人工跟进 "+rest.join("、")]:[])].join("\n");
  panel(`<h2>复核汇总</h2><p>汇总只计算已确认项。下载明细包含全部 ${rows.length} 条，待复核行保留首轮预审值。${rows.some(dirty)?"未确认修改不会导出。":""}</p>
  <textarea id="summary" aria-label="复核汇总" readonly>${esc(text)}</textarea>
  <div class="tools"><button id="copyText">复制汇总</button><button class="primary" id="csv">导出 CSV ↓</button></div>`);
  $("copyText").onclick=()=>copy(text);
  $("csv").onclick=download;
}
function cell(value){
  const s=String(value??"");
  const safe=/^[\s\u0000-\u001f]*[=+@\-＝＋＠－]/u.test(s)?"'"+s:s;
  return '"'+safe.replaceAll('"','""')+'"';
}
function download(){
  const fields=["需求编号","提交日","需求描述","人工复核","当前状态",...labels,"追问或跟进","修改字段",
    ...models.flatMap((_,i)=>["状态",...labels].map(k=>(i?"复跑":"首轮")+k))];
  const records=rows.map(r=>[r.id,r.day,r.text,r.reviewed?"已复核":"待复核",r.status,...r.saved,
    r.status==="可排期"?"":decision(r,r.saved).text,
    labels.filter((_,i)=>r.saved[i]!==r.original[i]).join("、"),...r.runs.flatMap(x=>[x.status,...x.values])]);
  const data=[fields,...records].map(line=>line.map(cell).join(",")).join("\r\n");
  const url=URL.createObjectURL(new Blob(["\ufeff",data],{type:"text/csv;charset=utf-8"}));
  const a=document.createElement("a");
  a.href=url;a.download="设计需求复核明细.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);
}
$("close").onclick=()=>document.querySelector("dialog").close();
$("export").onclick=summary;
$("help").onclick=()=>panel(`<h2>如何复核一批需求</h2>
  <p>当前内容来自已保存的${models.includes("mock")?"预录样例":"离线模型运行记录"}，页面不会调用模型、写回表格或发送群消息。</p>
  ${dual?`<h3>先看 ${rows.filter(diff).length} 条字段差异</h3><p>按五个业务字段精确比较，不计追问措辞。${rows.filter(changed).length} 条排期状态发生变化。蓝色标记表示差异，原文高亮为候选值的字面匹配，不能证明哪次正确。</p>`:""}
  <h3>核对原文后确认</h3><p>默认保留首轮结果。${dual?"点击蓝色候选或":"可"}手动修改字段。未提供的信息请留空并复制追问。日期异常的需求可转人工。确认只记录本地判断，不会通知任何人。</p>
  <h3>导出明细</h3><p>所有更改只在本页保留，关闭前请导出 CSV。修改已有结论后请再次确认。还原本条会取消本条的复核并恢复首轮值。</p>
  <small>输入批次 SHA-256 · ${esc(batch.digest.slice(0,16))}…</small>`);
$("pending").onclick=()=>{pending=!pending;refresh();};
$("tabs").onclick=e=>{
  if(e.target.dataset.tab){filter=e.target.dataset.tab;refresh();}
};
$("search").oninput=refresh;
$("queue").onclick=e=>{
  const button=e.target.closest("[data-index]");
  if(button){current=rows[button.dataset.index];draw();}
};
$("detail").oninput=e=>{
  if(e.target.dataset.edit!==undefined)edit(+e.target.dataset.edit,e.target.value);
};
$("detail").onclick=async e=>{
  const b=e.target.closest("button");
  if(!b)return;
  const r=current;
  if(r?.locked&&(b.dataset.field!==undefined||["confirm","reset"].includes(b.id)))return;
  if(b.dataset.field!==undefined){
    const i=+b.dataset.field;
    const v=clean(r.runs[b.dataset.run].values[i]);
    $("f"+i).value=v;edit(i,v);
    return;
  }
  switch(b.id){
    case "ask":copy(decision(r,r.draft).text);break;
    case "reset":
      if(interactive&&r.ticket)revoke(r);
      r.ticket=null;r.outcome=null;
      r.draft=[...r.original];r.saved=[...r.original];r.reviewed=false;r.status=r.runs[0].status;
      refresh();say("已恢复首轮结果");break;
    case "next":{
      const list=filtered();current=list[(list.indexOf(r)+1)%list.length];draw(true);break;
    }
    case "confirm":{
      const d=decision(r,r.draft);
      if(d.error||r.ticket)return;
      if(interactive){
        try{
          const answer=await request("/confirm",{id:r.id,values:r.draft});
          r.ticket=answer.ticket;r.outcome=null;
        }catch{say("确认失败，请检查字段或本机服务");return;}
      }
      r.saved=[...r.draft];r.reviewed=true;r.status=d.status;
      refresh();say(`${r.id} 已确认 · ${r.status}`);break;
    }
    case "clear":filter="全部";pending=false;$("search").value="";refresh();break;
  }
};
$("source").textContent=`${rows.length} 条需求 · ${[...new Set(models)].join(" / ")} · ${dual?`两轮记录对照 · ${rows.filter(diff).length} 条字段差异`:"单轮记录复核"}`;
