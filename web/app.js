const $ = sel => document.querySelector(sel);
const escapeHTML = value => String(value ?? "—").replace(/[&<>"']/g, c =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
let state, page="dispatch", tab="visits", selected="V01", tech="", filter="", busy=false;
const icons = [
  "M4 5h16v16H4zM8 3v4m8-4v4M4 10h16m-12 4h2m4 0h2m-8 3h2",
  "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6",
  "M12 3L2 20h20ZM12 9v4m0 3v.3",
  "M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2m10-14a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0m4-3a4 4 0 0 1 0 7m2 4q4 1 4 6"
];
const icon = i => `<svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${icons[i]}"/></svg>`;
const label = v => v.details.urgent && v.status==="review" ? "urgent" : v.status;
const badge = v => `<span class="status ${label(v)}">${label(v)[0].toUpperCase()+label(v).slice(1)}</span>`;
const id = v=>v.visit_id;
const find = key=>state.visits.find(v=>id(v)===key);
const slot = v => v.slot_id?.replace("-", " – ") || "—";
const options = (arr, current) => arr.map(([value, text])=>`<option value="${value}" ${current===value?"selected":""}>${text}</option>`).join("");
const button = (text, data, cls="") => `<button class="${cls}" ${data}>${text}</button>`;

async function request(path, body) {
  if(busy) return;
  busy = true;
  const post = path !== "state";
  $("#notice").textContent = post ? (path==="batch" ? "Running remaining simulated calls…" : "Saving decision…") : "";
  document.querySelectorAll("button").forEach(b=>b.disabled=true);
  try{
    const response = await fetch("/api/"+path, post ? {method:"POST",headers:{"content-type":"application/json","x-simulator":"shramii"},body:JSON.stringify(body||{})} : {});
    if(!response.ok){
      const err=await response.json();
      if(response.status===409) state=await (await fetch("/api/state")).json();
      throw new Error(typeof err.detail==="string"?err.detail:"Please check your reply and try again.");
    }
    state=await response.json();
    $("#notice").textContent="";
  }catch(error){ $("#notice").textContent=error.message; }
  finally{
    busy=false;
    document.querySelectorAll("button").forEach(b=>b.disabled=false);
    if(state) render();
  }
}
function send(raw,review) {
  const v=find(selected);
  return request("turn",{raw,review,visit:selected,revision:v.revision,run_id:state.run_id,event:crypto.randomUUID()});
}
function render(){
  const all=state.visits;
  const original=all.filter(v=>!v.joined_at), waiting=all.filter(v=>v.joined_at);
  const reviews=all.filter(v=>v.status==="review").sort((a,b)=>Number(b.details.urgent)-Number(a.details.urgent));
  const confirmed=state.schedule.length;
  const urgent=reviews.filter(v=>v.details.urgent).length;
  const offers=waiting.filter(v=>v.released_by).length;
  const left=all.filter(v=>["held","offered"].includes(v.status)&&!v.revision).length;
  const date=new Date(state.service_date+"T12:00:00+05:30").toLocaleDateString("en-IN",{weekday:"long",day:"numeric",month:"long",year:"numeric",timeZone:"Asia/Kolkata"});
  $("#date").textContent="New Delhi   /   "+date+"   ·   IST";
  document.body.className=page;
  $("#count").textContent=reviews.length;
  $("h1").textContent={dispatch:"Visit dispatch",review:"Review queue",schedule:"Technician schedule"}[page];
  document.querySelectorAll("[data-page]").forEach(b=>b.classList.toggle("active",b.dataset.page===page));
  $("#tools").innerHTML=page==="schedule"?
    `<select aria-label="Filter technician" id="tech">${options([["","All technicians"],...Object.entries(state.technicians)],tech)}</select>`+button("Print schedule","data-print","primary"):
    button("Reset batch","data-reset") + button(left?"▷  Run batch ("+left+")":all.some(v=>["held","offered"].includes(v.status))?"Awaiting replies":"✓  Batch complete",left?"data-run":"disabled","primary");
  $("#stats").innerHTML=[
    ["Original visits",original.length,original.filter(v=>["review","held"].includes(v.status)).length+" held · "+original.filter(v=>v.status==="cancelled").length+" cancelled"],
    ["Confirmed jobs",confirmed,(confirmed-waiting.filter(v=>v.status==="confirmed").length)+" original · "+waiting.filter(v=>v.status==="confirmed").length+" replacements"],
    ["Needs review",reviews.length,urgent+" urgent · "+(reviews.length-urgent)+" follow-up"],
    ["Waiting list",waiting.filter(v=>v.status==="waiting").length,offers+" of "+waiting.length+" received an offer"]
  ].map(([title,num,desc],i)=>`<div class="metric">${icon(i)}<strong>${title}</strong><b>${num}</b><span>${desc}</span></div>`).join("");
  $("footer").innerHTML=`<span>Simulated calls · Fictional bookings · ${state.mode==="rules"?"Rule-based extraction":"Local Ollama"}</span><span>${state.backend==="postgresql"?"PostgreSQL":"SQLite"} · ${state.mongo?(state.pending?state.pending+" audits pending":"MongoDB synced"):"Local audit outbox"}</span>`;
  if(page==="schedule") return schedule();
  const isReview=page==="review", isWaiting=tab==="waiting"&&!isReview;
  let list=isReview?reviews:isWaiting?waiting:original;
  if(filter&&!isReview) list=list.filter(v=>v.status===filter);
  if(!list.some(v=>id(v)===selected)) selected=list[0]?.visit_id;
  const filterOptions=(isWaiting?["waiting","offered","confirmed","declined","expired","review"]:["held","confirmed","review","cancelled"]).map(x=>[x,x[0].toUpperCase()+x.slice(1)]);
  const tabs=`<div class="tabs">${button("Visits · "+original.length,'data-tab="visits"',isWaiting?"":"active")}${button("Waitlist · "+waiting.length,'data-tab="waiting"',isWaiting?"active":"")}</div>
  <select id="filter" aria-label="Filter status">${options([["","All statuses"],...filterOptions],filter)}</select>`;
  $("#roster").innerHTML=`<div class="top">${isReview?"<h2>Open cases</h2><small>Urgent first</small>":tabs}</div>`+
    (list.length ? `<div class="scroll"><table><thead><tr><th>Customer</th><th class="device">Appliance</th><th>${isReview?"Reason":isWaiting?"Availability":"Time slot"}</th><th class="hide-mobile">${isWaiting?"Origin":"Tech"}</th><th>Status</th></tr></thead><tbody>`+
    list.map(v=>`<tr data-visit="${id(v)}" tabindex="0" class="${id(v)===selected?"selected":""}"><td class="name">${escapeHTML(v.name)}<span class="sub">${id(v)}${v.opt_out?" · No calls":""}</span></td>
    <td class="device">${v.appliance}</td><td>${isReview?escapeHTML(v.reason):isWaiting?v.windows.map(w=>w.replaceAll(":00","")).join(", "):`<span class="mono">${slot(v)}</span>`}</td>
    <td class="hide-mobile">${(isWaiting?v.released_by:v.technician_id)||"—"}</td><td>${badge(v)}</td></tr>`).join("")+"</tbody></table></div>":
    `<p class="empty">${isReview?"No cases need review.":"No visits match this filter."}</p>`);
  $("#inspector").hidden=!selected;
  if(selected) inspect(find(selected));
}
function inspect(v){
  const d=v.details, esc=escapeHTML;
  const active=["held","offered"].includes(v.status) && !v.opt_out;
  const bubble=(who,msg,me=false)=>`<div class="bubble ${me?'me':''}"><small>${who}</small>${esc(msg)}</div>`;
  const transcript=v.history.map(h=>(h.kind==="review"?bubble("Dispatcher",h.reason):bubble(h.kind==="timeout"?"Call event":"Customer",h.raw||"No answer",true))+(h.reply?bubble("Agent",h.reply):"")).join("");
  const menu="Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule.";
  const intro=v.joined_at&&!v.released_by||(!v.history.length&&!active)?"":bubble("Agent",menu);
  const composer=`<div class="chips">${["1 Confirm","2 Cancel","3 Move","No answer"].map((label,i)=>button(label,"data-key="+(i+1))).join("")}</div>
    <form id="reply" class="bubblebar"><input aria-label="Customer reply" name="raw" placeholder="Reply in Hindi or English…" maxlength="1500" required autocomplete="off"><button class="primary">Send</button></form>`;
  const review=`<form id="reviewForm"><h3>Record a decision</h3><input name="reviewer" placeholder="Reviewer name" aria-label="Reviewer" required maxlength="80">
   <select aria-label="Disposition" name="disposition">${v.opt_out?"":'<option value="resume">Resume simulated call</option>'}<option value="cancel">Cancel and release slot</option></select>
   <textarea name="reason" rows="2" placeholder="Reason for decision" aria-label="Review reason" required maxlength="500"></textarea>
   <button class="primary">Save review</button></form>`;
  $("#inspector").innerHTML=`<div class="top"><div class="identity"><div class="avatar">${v.name.split(" ").map(n=>n[0]).join("")}</div>
    <div><h2>${esc(v.name)}</h2><span class="sub">${id(v)} · ${v.appliance} · ${v.technician_id||"Unassigned"}</span></div></div>${badge(v)}</div>
    <div class="pad"><div class="eyebrow">Call transcript</div><div class="transcript">${intro+transcript||'<small>No call placed</small>'}</div>
    ${active?composer:""}<div class="reason ${d.urgent?"urgent":""}">${esc(v.reason)}</div>
    ${v.status==="review"&&page==="review"?review:""}</div>
    <div class="facts"><h3>Visit details</h3>
    ${[["Problem",d.problem],["Landmark",d.landmark],["Reserved",slot(v)],["Sources",v.sources.join(", ")||"—"]].map(([key,val])=>`<div><span>${key}</span>${esc(val)}</div>`).join("")}
    <details><summary>Extracted JSON</summary><pre>${esc(JSON.stringify(d,null,2))}</pre></details></div>`;
  const thread=$(".transcript");
  thread.scrollTop=thread.scrollHeight;
}
function schedule(){
  const jobs=state.schedule.filter(j=>!tech||j.technician_id===tech);
  $("#roster").innerHTML=`<div class="top"><h2>${tech?state.technicians[tech]:"Confirmed visits"}</h2><small>${jobs.length} jobs · ${state.free.length} open slots across all technicians</small></div><div class="scroll">
    <table><thead><tr><th>Technician</th><th>Time slot</th><th>Visit</th><th>Appliance issue</th><th>Landmark</th></tr></thead><tbody>`+
    jobs.map(j=>{const v=find(j.visit_id);return `<tr><td class="name">${state.technicians[j.technician_id]}<span class="sub">${j.technician_id}</span></td><td class="mono">${slot(v)}</td><td>${v.name}<span class="sub">${id(v)}</span></td><td>${escapeHTML(v.details.problem)}</td><td>${escapeHTML(v.details.landmark)}</td></tr>`}).join("")+"</tbody></table></div>"+(jobs.length?"":"<p class='empty'>No confirmed visits yet.</p>");
}
document.addEventListener("click",e=>{
  const el=e.target.closest("button,[data-visit]");
  if(!el||busy)return;
  const x=el.dataset;
  if(x.page){page=x.page;filter="";selected=null;render()}
  if(x.tab){tab=x.tab;filter="";selected=null;render()}
  if(x.visit){selected=x.visit;render();if(innerWidth<=850)$("#inspector").scrollIntoView({behavior:"smooth"})}
  if(x.key)send(x.key==="4"?null:x.key);
  if("run" in x)request("batch");
  if("print" in x)window.print();
  if("reset" in x)$("#reset").showModal();
  if(el.id==="startOver"){
    $("#reset").close();page="dispatch";tab="visits";filter="";selected="V01";
    request("reset?fresh="+$("#fresh").checked);$("#fresh").checked=false;
  }
});
document.addEventListener("keydown",e=>{if(e.target.dataset.visit&&e.key==="Enter")e.target.click()});
document.addEventListener("change",e=>{
  if(e.target.id==="tech"){tech=e.target.value;render()}
  if(e.target.id==="filter"){filter=e.target.value;render()}
});
document.addEventListener("submit",e=>{
  e.preventDefault();const values=Object.fromEntries(new FormData(e.target));
  if(e.target.id==="reviewForm")send(null,values);
  else if(values.raw.trim())send(values.raw.trim());
});
request("state");
