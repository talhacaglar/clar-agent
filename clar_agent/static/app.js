"use strict";
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
const button = (name, action, cls) => {
  const b = el("button", name, cls);
  b.type = "button";
  b.onclick = () => run(action);
  return b;
};
let data, plan, memory, busy=false, skipped=[], messageTimer, lastTime=0;
const nameOf = key => data.projects.find(p=>p.key===key)?.name || "Genel";
let picked=false;
const active = () => ["running","paused"].includes(data?.timer.phase);
const current = () => active() ? data.tasks.find(t=>t.id===data.timer.task_id) : picked ? plan?.choice : null;
const fmt = n=>String(n).padStart(2,"0");
const normalize = s=>s.toLocaleLowerCase("tr").replaceAll("ı","i").normalize("NFKD").replace(/[\u0300-\u036f]/g,"").replace(/[^a-z0-9]+/g," ").trim();
function notify(s){
  $("toast").textContent=s; $("toast").hidden=false; clearTimeout(messageTimer);
  messageTimer=setTimeout(()=>$("toast").hidden=true,3200);
}
async function run(fn) {
  if (busy) return;
  busy=true; $("error").hidden=true;
  document.querySelectorAll(".err").forEach(n=>n.remove());
  const pending=Array.from(document.querySelectorAll("button:not(:disabled):not(.cancel):not(#submit):not(#clear),select:not(:disabled)"));
  pending.forEach(b=>b.disabled=true);
  try{ await fn(); }catch(e){
    const open=document.querySelector("dialog[open]");
    if(open) open.append(el("p",e.message,"err"));
    else { $("error").textContent=e.message; $("error").hidden=false; }
  }finally{busy=false;pending.forEach(b=>b.disabled=false);}
}
async function api(path,body){
  const res=await fetch("/api/"+path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Clar":"1"},body:JSON.stringify(body)});
  const value=await res.json().catch(()=>({}));
  if(!res.ok) throw Error(value.error || "İsteği kontrol edip yeniden dene.");
  return value;
}
function options(select,label) {
  select.replaceChildren(new Option(label,""),...data.projects.map(p=>new Option(p.name,p.key)));
}
function viewTasks(){
  $("stats").textContent="Bugün  ·  "+data.today_minutes+" dk odak  ·  "+data.completed+" görev bitti";
  $("count").textContent=data.tasks.length;
  const rows=$("tasks");rows.replaceChildren();
  if(!data.tasks.length)rows.append(el("p","Açık görev yok. Bir görev ekleyebilir veya proje seçebilirsin."));
  const priorities={high:"Yüksek",medium:"Normal",low:"Düşük"};
  for(const t of data.tasks){
    const row=el("div",undefined,"task"+(current()?.id===t.id?" active":""));
    const done=button("✓",()=>confirmIt("Görev tamamlansın mı?",t.title,()=>command("done",t.id)),"done");
    done.setAttribute("aria-label","Tamamla · "+t.title);
    const select=async()=>{
      if(active())return notify("Önce açık oturumu bitir.");
      picked=true;skipped=[];await choose(t.id);
    };
    const title=button(t.title,select,"select");
    title.append(el("span",[t.project?nameOf(t.project):"", priorities[t.priority],t.estimate?t.estimate+" dk":"", t.due?"Son gün "+t.due.slice(0,10):"",t.status==="in_progress"?"Devam ediyor":""].filter(Boolean).join(" · ")));
    const arrow=button("↗",select,"arrow");arrow.setAttribute("aria-label","Seç · "+t.title);
    row.append(done,title,arrow);rows.append(row);
  }
}
function renderMemory(){
  const key=$("project").value, p=data.projects.find(a=>a.key===key), r=$("resources"), m=$("memory");
  r.replaceChildren();m.replaceChildren();
  for(const kind of p?.actions||[]){
    r.append(button({folder:"Klasör",editor:"VS Code",note:"Kaynak notu"}[kind]+" ↗",async()=>{await api("open",{project:key,kind});notify("Açma isteği gönderildi.");}));
  }
  if(key && current() && current().project!==key){
    r.append(button("Görevi bağla",()=>confirmIt("Görevi projeye bağla",current().title+" → "+nameOf(key),()=>command("bind",current().id,key))));
  }
  if(p && !active() && (plan.project!==key || !plan.choice)){
    r.append(button("Bu projeye odaklan",async()=>{picked=true;skipped=[];await choose(null,key);}));
  }
  if(memory.notes.length){
    m.append(el("h4","KALDIĞIN YER"));
    for(const item of memory.notes.slice(0,2)){
      m.append(el("p",item.body),el("small",new Date(item.created).toLocaleString("tr-TR",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})));
    }
    if(memory.notes.length>2){
      const d=el("details");d.append(el("summary","Önceki notlar"));
      memory.notes.slice(2).forEach(x=>d.append(el("p",x.body)));m.append(d);
    }
  }
  if(memory.head)m.append(el("h4","SON GIT DEĞİŞİKLİĞİ"),el("p",memory.head));
  if(memory.sources.length){
    m.append(el("h4","PROJE NOTLARINDAN"));
    memory.sources.forEach((s,i)=>{
      const d=el("details");d.open=i===0 && !memory.notes.length;
      d.append(el("summary",s.title || "Kaynak "+(i+1)),el("p",s.body));m.append(d);
    });
  }else if(!memory.head && !memory.notes.length){
    m.append(el("p","Proje seçerek son değişiklikleri görebilir veya bu görev için not bırakabilirsin."));
  }
}
function tick(){
  if(!data||!plan)return;
  const t=data.timer, running=t.phase==="running";
  let left=plan.block*60;
  if(active()){
    if(t.open_ended)left=t.elapsed_seconds+(running?Math.floor((Date.now()-lastTime)/1000):0);
    else left=running?Math.max(0,Math.ceil((t.ends_at_ms-Date.now())/1000)):t.remaining_seconds;
  }
  $("clock").textContent=fmt(Math.floor(left/60))+":"+fmt(left%60);
  $("clockLabel").textContent=active()?(running?(t.open_ended?"GEÇEN SÜRE":"KALAN SÜRE"):"DURAKLATILDI"):"ODAK SÜRESİ";
  $("progress").setAttribute("stroke-dasharray",(active() && t.total_seconds?Math.min(100,100*left/t.total_seconds):100)+" 100");
  if(running&&!t.open_ended&&!left&&!busy)run(refresh);
}
function render(){
  const t=data.timer,c=current(),panel=$("controls");panel.replaceChildren();
  const project=nameOf(plan.project);
  $("label").textContent=(active()?(t.type==="work"?"Odak oturumu":"Mola"):picked?"Yerel öneri":"Odak sayacı").toLocaleUpperCase("tr");
  let title=c?.title|| (plan.project?project:"Yeni bir çalışma");
  if(/^https?:\/\//i.test(title)){
    try{title=decodeURIComponent(new URL(title).pathname.split("/").filter(Boolean).pop()||title).replace(/[-_]/g," ");}catch{}
  }
  title=title.charAt(0).toLocaleUpperCase("tr")+title.slice(1);
  $("title").textContent=active()?(t.task_title|| (t.type==="work"?(plan.project?project:"Odak oturumu"):"Mola")):title;
  $("why").textContent=active()?project:[plan.project?project:"",plan.choice?.why||"Serbest odak",plan.block+" dk"].filter(Boolean).join(" · ");
  $("first").textContent=active()?((t.task_id||plan.project?plan.first:"")):plan.first;
  const compact=!picked && !active();
  document.querySelector(".hero").classList.toggle("compact",compact);
  $("duration").hidden=active()||data.pending_break;
  if(compact){
    $("title").textContent=data.pending_break?"Mola zamanı":"Odak oturumu";
    $("why").textContent="";$("first").textContent="";
  }
  if(active()){
    panel.append(button(t.phase==="running"?"Duraklat":"Devam et",()=>command(t.phase==="running"?"pause":"resume"),"primary"),
     button("Oturumu bitir",()=>confirmIt("Sayacı durdur?", "Görev açık kalır. Kaldığın yeri not bırakabilirsin.",()=>command("stop"))));
  }else if(data.pending_break){
    panel.append(button("Bekleyen molayı atla",()=>command("skip"),"primary"));
  }else{
    panel.append(button("▶  "+plan.block+" dk başlat",()=>command("start",c?.id),"primary"));
    if(data.tasks.length && (!picked || data.tasks.length>1))panel.append(button(picked?"Başka öner":"Yerel öneri",async()=>{
      if(c)skipped.push(normalize(c.title));
      picked=true;
      if(!data.tasks.some(t=>!skipped.includes(normalize(t.title))))skipped=[];
      await choose();
    }));

  }
  tick();viewTasks();renderMemory();
}
async function choose(task=null,project=""){
  if(active()){
    task=data.timer.task_id;
    project=task?"":(sessionStorage.getItem("focusProject")||"");
  }
  const next=await api("plan",{minutes:Number($("duration").value),task:task||null,project,skip:skipped});
  if(active() && !data.timer.task_id) next.choice=null;
  if(!picked && !active()){
    next.choice=null; next.block=next.minutes; next.project=project;
    next.memory=project?await api("context",{project}):{notes:[],sources:[]};
  }
  plan=next;data={...data,...plan};lastTime=Date.now();
  if(!Array.from($("duration").options).some(o=>Number(o.value)===plan.minutes))$("duration").add(new Option(plan.minutes+" dk",plan.minutes));
  $("duration").value=plan.minutes;
  $("project").value=plan.project;memory=plan.memory;render();
}
async function refresh(){
  const old=data ? current()?.id : null;
  const selected=$("project").value;
  data=await api("state");lastTime=Date.now();
  $("connection").textContent=data.configured?"Hazır":"Yerel";
  if(active())picked=true;
  options($("project"),"Proje seç");options($("newproject"),"Genel");
  skipped=[];
  const ongoing=sessionStorage.getItem("focusProject")||"";
  await choose(data.tasks.some(t=>t.id===old)?old:null,old?"":selected||ongoing);
}
async function command(action,task=null,project=""){
  await api("action",{action,task:task||null,minutes:plan.block,started:data.timer.started_at_ms,project});
  if(action==="start") {
    sessionStorage.setItem("focusProject",task?"":plan.project);

  }
  await refresh();
  if(action==="stop") {
    sessionStorage.removeItem("focusProject");

    noteDialog();
  }
  if(action==="done")notify("Görev tamamlandı.");
}
function confirmIt(title,detail,click){
  $("question").textContent=title;$("detail").textContent=detail;$("confirm").showModal();
  $("ok").onclick=()=>run(async()=>{$("confirm").close();await click();});
}
function noteDialog(){
  const key=$("project").value, t=current();
  if(!key&&!t)return notify("Önce bir proje seç.");
  $("memo").value="";
  $("noteFor").textContent=[key?nameOf(key):"", t && (t.project===key || !key)?t.title:""].filter(Boolean).join(" · ");
  $("note").showModal();$("memo").focus();
}
const form=(id,action)=>$(id).onsubmit=e=>{e.preventDefault();run(action);};
$("duration").onchange=()=>run(()=>choose(current()?.id||null,plan.project));
$("refresh").onclick=()=>run(refresh);
$("new").onclick=()=>{$("addition").reset();$("add").showModal();};
form("addition",async()=>{
 const fields=Object.fromEntries(new FormData($("addition")));
 const result=await api("tasks",{...fields,estimate:Number(fields.estimate)||null,due:fields.due||null});
 $("add").close();picked=true;skipped=[];await choose(result.id);notify("Focus’a eklendi.");
});
$("project").onchange=()=>run(async()=>{
 const key=$("project").value;
 memory=await api("context",{project:key});
 renderMemory();
});
$("write").onclick=noteDialog;
form("save",async()=>{
 const project=$("project").value,t=current();
 const task=(!project || project===t?.project)?t?.id:null;
 await api("note",{project,task:task||null,text:$("memo").value});
 $("note").close();$("memo").value="";
 memory=await api("context",{project,q:""});
 if(task || (!t && project===plan.project)) await choose(task,project);else renderMemory();
 notify("Not bu cihazda kaydedildi.");
});
document.querySelectorAll(".cancel").forEach(b=>b.onclick=()=>b.closest("dialog").close());
document.querySelectorAll("dialog").forEach(d=>d.addEventListener("close",()=>d.querySelectorAll(".err").forEach(e=>e.remove())));
$("date").textContent=new Date().toLocaleDateString("tr-TR",{weekday:"long",day:"numeric",month:"long"});
setInterval(tick,1000);
setInterval(()=>{if(data && !busy && !document.hidden && !document.querySelector("dialog[open]"))run(async()=>{
 const s=await api("state");
 if(JSON.stringify(s.tasks)!==JSON.stringify(data.tasks)||s.timer.phase!==data.timer.phase||s.timer.task_id!==data.timer.task_id||s.pending_break!==data.pending_break)await refresh();
 else{data.timer=s.timer;lastTime=Date.now();tick();}
});},20000);
run(refresh);

// The composer stays independent of the Focus clock, including during model calls.
const input=$("query"), thread=$("thread"), share=$("share");
let chatBusy=false;
let messages=JSON.parse(sessionStorage.getItem("chat")||"[]");
share.checked=sessionStorage.getItem("share")==="yes";
share.onchange=()=>sessionStorage.setItem("share",share.checked?"yes":"no");
function storeChat(){
  messages=messages.slice(-16);
  sessionStorage.setItem("chat",JSON.stringify(messages));
}
function resizeInput(){
  input.style.height="auto";
  input.style.height=Math.min(input.scrollHeight+2,170)+"px";
}
function setChatBusy(on){
  chatBusy=on;
  $("submit").disabled=on;
  $("clear").disabled=on;
  share.disabled=on;
  $("submit").textContent=on?"Bekle…":"Gönder ↑";
}
function drawChat(){
  thread.replaceChildren();
  $("clear").hidden=!messages.length;
  for(const m of messages){
    const row=el("article",undefined,m.role);
    if(m.role==="clar"){
      const sources=[m.model||"Clar",...(m.tools||[])];
      row.append(el("h4",sources.join(" · ")));
    }
    row.append(el("p",m.text));
    if(m.proposal){
      const list=el("ol");
      for(const s of m.proposal.steps)list.append(el("li",s));
      row.append(list);
      if(!m.status){
        const buttons=el("div",undefined,"actions");
        buttons.append(button("Uygula",()=>resolvePlan(m,true),"primary"),
                       button("Vazgeç",()=>resolvePlan(m,false)));
        row.append(buttons);
      }
    }
    if(m.proposal_error)row.append(el("p",m.proposal_error,"chatError"));
    if(m.needs_access&&!m.status){
      const buttons=el("div",undefined,"actions");
      const allow=el("button","Paylaşımı aç ve yanıtla","primary");
      allow.type="button";
      allow.onclick=()=>grantAndRetry(m);
      buttons.append(allow);
      row.append(buttons);
    }
    if(m.status)row.append(el("p",m.status,"outcome"));
    thread.append(row);
  }
  thread.scrollTop=thread.scrollHeight;
}
async function resolvePlan(m,apply){
  if(m.status)return;
  const token=m.proposal.token;
  try{
    const result=await api(apply?"confirm":"cancel",{token});
    m.status=!apply?"Vazgeçildi.":result.ok?"Uygulandı.":(result.done.length?"Tamamlananlar\n"+result.done.join("\n")+"\n":"")+result.error;
  }catch(e){
    m.status=e.message+" Durumu kontrol et.";
  }
  storeChat();drawChat();
  if(apply)await refresh();
}
function forgetPending(){
  const last=messages.at(-1);
  if(last?.proposal&&!last.status){
    last.status="Öneri uygulanmadı.";
    api("cancel",{token:last.proposal.token}).catch(()=>{});
  }
  if(last?.needs_access)last.needs_access=false;
}
async function grantAndRetry(m){
  if(chatBusy||!m.retry)return;
  const retry=m.retry;
  share.checked=true;
  sessionStorage.setItem("share","yes");
  const idx=messages.indexOf(m);
  if(idx>=0)messages.splice(idx,1);
  if(messages.at(-1)?.role==="user"&&messages.at(-1).text===retry)messages.pop();
  if(input.value.trim()===retry)input.value="";
  storeChat();drawChat();
  await sendChat(retry);
}
$("clear").onclick=()=>{
  if(chatBusy)return;
  forgetPending();messages=[];storeChat();drawChat();input.focus();
};
async function sendChat(message){
  if(chatBusy||!message)return;
  setChatBusy(true);
  forgetPending();
  const history=messages.slice(-8).map(m=>({
    role:m.role,text:[m.text,...(m.proposal?.steps||[]),m.status].filter(Boolean).join("\n").slice(0,8500)
  }));
  messages.push({role:"user",text:message});
  resizeInput();drawChat();
  const waiting=el("p","Clar düşünüyor…","waiting");
  thread.append(waiting);thread.scrollTop=thread.scrollHeight;
  try{
    const r=await api("chat",{message,history,minutes:Number($("duration").value),
      share:share.checked,project:share.checked?$("project").value:""});
    messages.push({
      role:"clar",
      text:r.reply,
      tools:r.tools,
      proposal:r.proposal,
      proposal_error:r.proposal_error,
      needs_access:r.needs_access,
      retry:r.needs_access?message:"",
    });
    if(r.needs_access&&!input.value)input.value=message;
    storeChat();drawChat();
  }catch(err){
    messages.pop();drawChat();
    if(!input.value)input.value=message;
    thread.append(el("p",err.message,"chatError"));thread.scrollTop=thread.scrollHeight;
  }finally{
    setChatBusy(false);resizeInput();input.focus({preventScroll:true});
  }
}
$("ask").onsubmit=async e=>{
  e.preventDefault();
  const message=input.value.trim();
  if(chatBusy||!message)return;
  input.value="";
  await sendChat(message);
};
input.oninput=resizeInput;
input.onkeydown=e=>{
  if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){
    e.preventDefault();
    if(!chatBusy)$("ask").requestSubmit();
  }
};
drawChat();
