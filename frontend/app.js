"use strict";
const $=s=>document.querySelector(s);
const content=$("#content"); let me=null, page="search", timer=null, toastTimer=null, selectedDoc=null, currentAudio=null, stopRecording=null;
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==null&&text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
const button=(text,action,cls="ghost small")=>{const b=el("button",text,cls);b.type="button";b.addEventListener("click",action);return b};
const pill=v=>el("span",String(v),"pill "+String(v).toLowerCase().replace(/[^a-z-]/g,""));
function toast(message,error=false){const t=$("#toast");($("#dialog").open?$("#dialog"):document.body).append(t);t.textContent=message;t.classList.add("show");t.classList.toggle("error",error);clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove("show"),3500)}
async function api(route,options={}){
 const method=options.method||"GET",headers={...(options.headers||{})};
 if(me&&method!=="GET")headers["X-CSRF-Token"]=me.csrf;
 if(options.json!==undefined){headers["Content-Type"]="application/json";options.body=JSON.stringify(options.json)}
 const res=await fetch("/api/v1"+route,{...options,method,headers,credentials:"same-origin"}).catch(()=>{throw Error("Couldn’t reach VaultSearch. Check your connection and try again.")});
 const data=await res.json().catch(()=>({detail:"Invalid server response."}));
 if(!res.ok){if(res.status===401&&route!=="/auth/login"){showLogin();}throw Error(typeof data.detail==="string"?data.detail:"Request failed ("+res.status+").")}
 return data;
}
const symbols={
 book:"M12 6C9 3 5 3 2 3v15c4 0 7 1 10 3 3-2 6-3 10-3V3c-3 0-7 0-10 3v15M5 7l4 1.4M5 11l4 1.4M15 9l4-2M15 13l4-2",
 search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
 library:"M4 4v16M8 4v16M12 4v16M16 5l5 14",
 grid:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
 folder:"M2 6q0-2 2-2h5l2 3h9q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z",
 layers:"M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
 user:"M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21q0-6 8-6t8 6",
 users:"M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 20q0-5 7-5t7 5M17 4q6 4 0 8M18 15q4 1 4 5",
 clock:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
 exit:"M10 4H4v16h6M9 12h12m-5-5 5 5-5 5",
 upload:"M4 15v5h16v-5M12 15V3m-5 5 5-5 5 5",
 menu:"M3 5h18M3 12h18M3 19h18",close:"M6 6l12 12M6 18 18 6",
 arrow:"M3 12h17m-6-6 6 6-6 6",lock:"M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3",
 eye:"M2 12Q12-3 22 12 12 27 2 12M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
 hide:"M3 3l18 18M4 8l-2 4q6 8 13 6M9 6q7-3 13 6l-2 3",
 info:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 7.5v.4",
 mic:"M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0M12 18v4",
 speaker:"M3 9h4l5-5v16l-5-5H3zM16 8q4 4 0 8M19 5q6 7 0 14",
 file:"M5 2h9l5 5v15H5zM14 2v6h5M9 12h6M9 16h5",
 filter:"M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0"
};
function icon(name){
 const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
 svg.setAttribute("viewBox","0 0 24 24");svg.setAttribute("aria-hidden","true");
 path.setAttribute("d",symbols[name]);svg.append(path);return svg
}
document.querySelectorAll("[data-icon]").forEach(i=>i.replaceWith(icon(i.dataset.icon)));
$("#reveal").onclick=()=>{
 const pass=$("#login-password"),show=pass.type==="password";
 pass.type=show?"text":"password";$("#reveal").replaceChildren(icon(show?"hide":"eye"));
 $("#reveal").setAttribute("aria-label",show?"Hide password":"Show password")
};
function drawer(open){
 $(".sidebar").classList.toggle("open",open);$(".main-shell").inert=open;
 $("#menu-button").setAttribute("aria-expanded",String(open));
 $("#shade").classList.toggle("visible",open);
 if(open)$("#close-nav").focus()
}
$("#menu-button").onclick=()=>drawer(true);matchMedia("(max-width: 820px)").addEventListener("change",()=>drawer(false));
$("#shade").onclick=$("#close-nav").onclick=()=>drawer(false);
document.addEventListener("keydown",e=>{
 if(e.key==="Escape"&&$(".sidebar").classList.contains("open"))drawer(false)
});
$("#upload").onclick=guarded(quickPdfUpload);
async function getLibrary(){
 const items=[];
 for(let offset=0;;offset+=100){
  const batch=await api("/documents?limit=100&offset="+offset);
  items.push(...batch.items);
  if(batch.items.length<100)return {items}
 }
}
function showLogin(){
 if(stopRecording)stopRecording();
 if(currentAudio)currentAudio.pause();
 me=null;selectedDoc=null;page="login";clearInterval(timer);drawer(false);
 $("#dialog").close();$("#dialog-body").replaceChildren();content.replaceChildren();
 $("#app").classList.add("hidden");$("#login").classList.remove("hidden");
 $("#login-password").value="";$("#login-password").type="password";
 $("#reveal").replaceChildren(icon("eye"));$("#reveal").setAttribute("aria-label","Show password");
}
function showApp(person){
 me=person;$("#login").classList.add("hidden");$("#app").classList.remove("hidden");
 $("#identity").textContent=person.username;$("#role").textContent=person.role==="admin"?"Administrator":"Employee";
 $("#avatar").textContent=person.username[0].toUpperCase();
 document.querySelectorAll(".admin-only").forEach(x=>x.classList.toggle("hidden",person.role!=="admin"));
 navigate("search")
}
const noAnswer="I couldn’t find that in your documents.";
function highlighted(text,question){
 const p=el("p",null,"answer-text");
 const stop=new Set("what how why when where which who is are was were the this that your with from about and for can could would should".split(" "));
 const query=new Set((question.toLocaleLowerCase().match(/[\p{L}\p{N}_]+/gu)||[]).filter(x=>x.length>=3&&!stop.has(x)));
 let end=0;
 for(const m of text.matchAll(/[\p{L}\p{N}_]+/gu)){
  p.append(document.createTextNode(text.slice(end,m.index)));
  const token=m[0];p.append(query.has(token.toLocaleLowerCase())?el("mark",token):document.createTextNode(token));end=m.index+token.length
 }
 p.append(document.createTextNode(text.slice(end)));return p
}
function answerBox(items,speechReady,question="",title="Answer",composed=null){
 const box=el("article",null,"answer-box"),head=el("div",null,"result-head");
 head.append(el("h2",title));box.append(head);
 const refs=new Map(),seen=new Set(),lines=[];
 for(const item of items){
  if(!refs.has(item.document_id))refs.set(item.document_id,{item,number:refs.size+1,locations:new Set()});
  refs.get(item.document_id).locations.add(item.locator)
 }
 function citations(paragraph,itemsForPart){
  const unique=new Map();
  for(const item of itemsForPart){const ref=refs.get(item.document_id);if(!ref)continue;if(!unique.has(ref.number))unique.set(ref.number,{ref,locators:new Set()});unique.get(ref.number).locators.add(item.locator)}
  if(!unique.size)return;
  const cite=el("sup",[...unique.keys()].join(","));
  cite.title=[...unique.values()].map(x=>x.ref.item.title+" · "+[...x.locators].join(", ")).join("; ");
  cite.setAttribute("aria-label","Sources "+cite.textContent+"; "+cite.title);paragraph.append(cite)
 }
 if(composed?.paragraphs?.length){
  box.append(el("span",composed.mode==="related_context"?"Combined related passages":"Combined from cited document facts","composition-badge"));
  if(composed.multiple_values)box.append(el("p","The sources report multiple relevant values. Check which source and policy applies.","warning"));
  for(const segments of composed.paragraphs){
   const p=el("p",null,"answer-text composed-answer");
   let spoken="";
   for(const segment of segments){
    const part=highlighted(segment.text,question);
    p.append(...Array.from(part.childNodes));
    spoken+=segment.text;
    citations(p,(segment.citations||[]).map(i=>items[i-1]).filter(Boolean))
   }
   if(spoken.trim()){lines.push(spoken.trim());box.append(p)}
  }
  if(composed.partial&&composed.unanswered_parts?.length){
   const parts=el("div",null,"warning");parts.append(el("strong","Not established by the documents:"));
   const list=el("ul");for(const q of composed.unanswered_parts)list.append(el("li",q));parts.append(list);box.append(parts)
  }
  const details=el("details",null,"supporting-evidence");details.append(el("summary","Show supporting passages"));
  for(const item of items){
   const p=highlighted(item.text,question);citations(p,[item]);
   details.append(el("div",item.title+" · "+item.locator,"citation"),p)
  }
  box.append(details)
 }else{
  for(const item of items){
   const text=item.text.trim(),key=text.replace(/\s+/g," ").toLowerCase();if(!text||seen.has(key))continue;
   seen.add(key);lines.push(text);
   const p=highlighted(text,question);citations(p,[item]);box.append(p)
  }
 }
 if(speechReady){const read=button("Read aloud",guarded(()=>speakText(lines.join("\n"))));read.prepend(icon("speaker"));head.append(read)}
 const sources=el("footer",null,"sources");
 for(const {item,number,locations} of refs.values()){
  const row=el("div",null,"source-line"),info=el("div",null,"citation");
  info.append(el("strong",number+". "+item.title),el("span",item.source_name+" · "+[...locations].join(", ")+" · v"+item.version));
  const tools=actions();tools.setAttribute("aria-label","Feedback for "+item.title);
  for(const [label,useful] of [["Useful",true],["Not useful",false]]){
   const b=button(label,guarded(async()=>{await api("/feedback",{method:"POST",json:{document_id:item.document_id,useful}});tools.querySelectorAll("button").forEach(x=>x.setAttribute("aria-pressed",String(x===b)));toast("Feedback saved.")}));
   b.setAttribute("aria-pressed","false");tools.append(b)
  }
  tools.append(button("Analyze",guarded(()=>analyzeDocument(item.document_id))));row.append(info,tools);sources.append(row)
 }
 box.append(sources);return {box,spoken:lines.join("\n")}
}
async function renderSearch(){
 const session=me;
 const [lib,vs,sem]=await Promise.all([getLibrary(),api("/voice/status").catch(()=>({})),api("/semantic/status").catch(()=>({ready:false}))]);
 if(page!=="search"||session!==me)return;
 const panel=el("section",null,"ask");
 const header=el("div",null,"ask-title");
 header.append(icon("book"),el("h1","Ask your documents"));
 const mode=el("div",sem.ready&&sem.points>0?"Semantic + keyword retrieval":"Keyword + sparse vector retrieval","semantic-mode");
 if(!sem.ready){mode.title=sem.reason||"Optional local encoder not installed."}
 else if(!sem.points)mode.title="Semantic model installed; index documents first."
 const form=el("form",null,"composer");
 const [sl,source]=select("Search in",[{label:"All documents",value:""},...lib.items.map(d=>({label:d.title+" · "+d.source_name,value:String(d.id)}))],[String(selectedDoc||"")]);
 sl.className="scope";sl.prepend(icon("folder"));
 const q=el("textarea");q.rows=2;q.required=true;q.maxLength=500;
 q.placeholder="What would you like to know?";q.setAttribute("aria-label","Question");
 const submit=el("button","Ask","primary");submit.append(icon("arrow"));
 const mic=button(null,()=>{},"mic");mic.title="Record question";mic.setAttribute("aria-label","Record question");mic.append(icon("mic"));
 const hint=el("span",null,"voice-indicator");hint.setAttribute("role","status");
 const [dl,dept]=input("Department","text","",false);dept.placeholder="All departments";
 const [tl,type]=select("File type",[{label:"All types",value:""},...["pdf","docx","xlsx","csv","txt","md"].map(value=>({label:value.toUpperCase(),value}))]);
 const filters=el("div",null,"filters hidden");
 const filterBtn=button("Filters",()=>{
  const closed=filters.classList.toggle("hidden");filterBtn.setAttribute("aria-expanded",String(!closed))
 },"ghost small");filterBtn.prepend(icon("filter"));filterBtn.setAttribute("aria-expanded","false");
 const reset=button("Reset",()=>{dept.value=type.value="";changeScope()},"ghost small");
 filters.append(dl,tl,reset);
 const auto=el("input");auto.type="checkbox";const autoLabel=el("label",null,"inline-label");
 autoLabel.append(auto,document.createTextNode("Read aloud"));
 const bar=el("div",null,"bar");bar.append(filterBtn);
 if(vs.speech_ready)bar.append(autoLabel);
 bar.append(mic,submit);
 setupMic(mic,q,hint,vs);
 if(!vs.recognition_ready)mic.title="Voice input unavailable";
 form.append(sl,q,filters,bar);
 const reply=el("section",null,"reply");reply.setAttribute("aria-live","polite");reply.setAttribute("aria-label","Answer and related questions");
 const shelf=el("section",null,"shelf");
 const shelfHead=el("div",null,"result-head");shelfHead.append(el("h2","Your documents"),button("View library",()=>navigate("library")));
 shelfHead.lastChild.append(icon("arrow"));shelf.append(shelfHead);
 if(!lib.items.length)shelf.append(el("p",me.role==="admin"?"Upload a PDF to ask your first question.":"No documents have been shared with you yet.","empty"));
 for(const d of lib.items.slice(0,4)){
  const row=button(null,()=>{source.value=String(d.id);changeScope();q.focus()},"doc-row");
  const name=el("span");name.append(el("strong",d.title),el("small",d.department+" · "+d.source_name));
  row.append(icon("file"),name,icon("arrow"));shelf.append(row)
 }
 panel.append(header,mode,form,hint,reply,shelf);content.replaceChildren(panel);
 let revision=0;
 function changeScope(){
  revision++;selectedDoc=Number(source.value)||null;reply.replaceChildren();
  filterBtn.classList.toggle("filtered",!!(dept.value.trim()||type.value));
  for(const [i,row] of [...shelf.querySelectorAll(".doc-row")].entries())row.setAttribute("aria-pressed",String(lib.items[i].id===selectedDoc));
  if(currentAudio)currentAudio.pause()
 }
 changeScope();source.onchange=type.onchange=dept.oninput=changeScope;
 q.onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!submit.disabled)form.requestSubmit()}};
 q.oninput=()=>{revision++;if(currentAudio)currentAudio.pause()};
 form.onsubmit=e=>{e.preventDefault();return ask(q.value.trim())};
 async function ask(question,autocorrect=true){
  if(submit.disabled)return;
  if(!question){q.focus();return}
  const token=++revision;
  if(currentAudio)currentAudio.pause();
  q.value=question;
  submit.disabled=true;submit.replaceChildren("Finding…");reply.setAttribute("aria-busy","true");
  reply.replaceChildren();
  try{
   const result=await api("/search",{method:"POST",json:{question,autocorrect,department:dept.value.trim()||null,file_type:type.value||null,document_id:selectedDoc,limit:8}});
   if(!panel.isConnected||token!==revision)return;
   let spoken=noAnswer;
   if(result.status==="insufficient_evidence"||result.evidence?.length===0){
    reply.append(el("p",result.related_evidence?.length?"I couldn’t verify an exact answer. See related source passages below.":noAnswer,"miss"))
   }else{
    if(result.corrected_question){
     const note=el("div",null,"correction");
     q.value=result.corrected_question;
     const label=el("span","Spelling corrected from ");
     label.append(el("strong","“"+question+"”"));
     note.append(label,button("Use original wording",()=>ask(question,false)));
     reply.append(note)
    }
    const answer=answerBox(result.evidence,vs.speech_ready,result.corrected_question||question,"Answer",result.answer);
    reply.append(answer.box);spoken=answer.spoken
   }
   if(result.related_evidence?.length){
    const relatedContext=el("div",null,"semantic-context");
    relatedContext.append(el("p","These passages are semantically related, but the source does not establish an exact answer to your question.","muted"),answerBox(result.related_evidence,vs.speech_ready,question,"Related source passages",result.related_answer).box);reply.append(relatedContext)
   }
   if(result.suggestions?.length){
    const related=el("section",null,"related");
    related.append(el("h2","Related questions"));
    for(const text of result.suggestions){
     const follow=button(text,()=>ask(text),"follow-up");
     follow.append(icon("arrow"));related.append(follow)
    }
    reply.append(related)
   }
   if(reply.getBoundingClientRect().top<0){
    reply.scrollIntoView({block:"start"})
   }
   if(auto.checked)speakText(spoken).catch(err=>toast(err.message,true))
  }catch(err){
   if(token===revision)reply.replaceChildren(el("p",err.message,"warning"))
  }finally{
   submit.disabled=false;submit.replaceChildren("Ask",icon("arrow"));reply.removeAttribute("aria-busy")
  }
 }
}
$("#login-form").addEventListener("submit",async e=>{e.preventDefault();$("#login-error").textContent="";const b=e.target.querySelector("button[type=submit]");b.disabled=true;try{showApp(await api("/auth/login",{method:"POST",json:{username:$("#login-user").value,password:$("#login-password").value}}))}catch(err){$("#login-error").textContent=err.message}finally{b.disabled=false}});
$("#logout").addEventListener("click",async()=>{try{await api("/auth/logout",{method:"POST"});showLogin()}catch(e){toast(e.message,true)}});

$("#nav").addEventListener("click",e=>{const b=e.target.closest("button[data-page]");if(b)navigate(b.dataset.page)});
$("#dialog-close").addEventListener("click",()=>$("#dialog").close());
function dialog(title,body){$("#dialog-title").textContent=title;$("#dialog-body").replaceChildren(body);if(!$("#dialog").open)$("#dialog").showModal();$("#dialog").scrollTop=0}
function pageHead(title,subtitle){const wrap=el("div",null,"page-head");const info=el("div");info.append(el("h1",title),el("p",subtitle));wrap.append(info);content.append(wrap);return wrap}
function card(title){const c=el("section",null,"card");if(title)c.append(el("h2",title));content.append(c);return c}
function loading(){content.replaceChildren(el("div","Loading…","empty"))}
function table(parent,headers,rows){const wrap=el("div",null,"table-wrap"),t=el("table"),head=el("thead"),hr=el("tr");headers.forEach(h=>hr.append(el("th",h)));head.append(hr);const body=el("tbody");rows.forEach(row=>{const tr=el("tr");row.forEach((value,i)=>{const td=el("td");td.dataset.label=headers[i];if(value instanceof Node)td.append(value);else td.textContent=value??"—";tr.append(td)});body.append(tr)});t.append(head,body);wrap.append(t);parent.append(wrap);if(!rows.length)parent.append(el("p","No records yet.","empty"))}
function input(label,type="text",value="",required=true){const l=el("label",label);const i=el("input");i.type=type;i.value=value;i.required=required;l.append(i);return [l,i]}
function select(label,options,selected=[],multi=false){const l=el("label",label),s=el("select");s.multiple=multi;s.required=multi;for(const item of options){const o=el("option",typeof item==="string"?item:item.label);o.value=typeof item==="string"?item:item.value;if(selected.includes(o.value))o.selected=true;s.append(o)}l.append(s);return [l,s]}
const values=s=>Array.from(s.selectedOptions).map(x=>x.value);
function actions(...buttons){const d=el("div",null,"actions");d.append(...buttons);return d}
function guarded(fn){return async(...args)=>{try{await fn(...args)}catch(e){toast(e.message,true)}}}
async function navigate(which){if(stopRecording)stopRecording();if(currentAudio)currentAudio.pause();clearInterval(timer);page=which;drawer(false);document.body.dataset.view=which;$("#section").textContent=["search","library"].includes(which)?"Workspace":"Administration";window.scrollTo(0,0);document.querySelectorAll("[data-page]").forEach(x=>x.classList.toggle("active",x.dataset.page===which));$("#crumb").textContent=({search:"Search",library:"Library",dashboard:"Admin overview",documents:"Documents",jobs:"Indexing",users:"Users and groups",audit:"Audit log"})[which];loading();try{await ({search:renderSearch,library:renderLibrary,dashboard:renderDashboard,documents:renderDocuments,jobs:renderJobs,users:renderUsers,audit:renderAudit})[which]()}catch(e){content.replaceChildren(el("p",e.message,"warning"))}content.focus({preventScroll:true})}
async function quickPdfUpload(){
 const gs=await api("/admin/groups"), form=el("form");
 const [fl,file]=input("Choose PDF","file");file.accept=".pdf";
 const [tl,title]=input("Document title");
 const [dl,dept]=input("Department","text","General");
 const [gl,groups]=select("Authorized groups",gs.items,["employee"],true);
 form.append(fl,tl,dl,gl,el("p","Up to 20 MB. Scanned pages need OCR support. Only selected groups can search this file.","muted"));
 const sub=el("button","Upload, index & ask","primary");form.append(sub);
 file.addEventListener("change",()=>{if(file.files[0]&&!title.value)title.value=file.files[0].name.replace(/\.pdf$/i,"")});
 form.addEventListener("submit",async e=>{e.preventDefault();sub.disabled=true;try{
 const data=new FormData();data.append("file",file.files[0]);data.append("title",title.value);data.append("department",dept.value);data.append("source_key","pdf:"+crypto.randomUUID());values(groups).forEach(g=>data.append("groups",g));
 const r=await api("/admin/documents",{method:"POST",body:data});sub.textContent="Indexing PDF…";
 for(let i=0;i<30;i++){await new Promise(resolve=>setTimeout(resolve,1000));const jobs=await api("/admin/jobs");const job=jobs.items.find(j=>j.id===r.job_id);
 if(job&&job.status==="complete"){selectedDoc=JSON.parse(job.result_json).document_id;$("#dialog").close();toast("Your PDF is ready to search.");navigate("search");return}
 if(job&&job.status==="failed")throw Error(job.error||"Indexing failed.");}
 $("#dialog").close();toast("PDF queued. Check indexing progress.");navigate("jobs");
 }catch(err){toast(err.message,true)}finally{sub.disabled=false;sub.textContent="Upload, index & ask"}});
 dialog("Upload a PDF",form);
}
async function speakText(text){
 if(currentAudio){currentAudio.pause();if(currentAudio.dataset.url)URL.revokeObjectURL(currentAudio.dataset.url)}
 const r=await fetch("/api/v1/voice/speak",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":me.csrf},body:JSON.stringify({text:text.slice(0,2200)}),credentials:"same-origin"});
 if(!r.ok){const data=await r.json().catch(()=>({detail:"Speech output failed."}));throw Error(data.detail||"Speech output failed.")}
 const url=URL.createObjectURL(await r.blob());currentAudio=new Audio(url);currentAudio.dataset.url=url;currentAudio.addEventListener("ended",()=>URL.revokeObjectURL(url),{once:true});
 try{await currentAudio.play()}catch(e){URL.revokeObjectURL(url);throw Error("Browser blocked sound. Click Read answer again.")}
}
function wavBlob(samples,sourceRate){
 const length=Math.floor(samples.length*16000/sourceRate),buffer=new ArrayBuffer(44+length*2),v=new DataView(buffer);
 const str=(offset,s)=>{for(let i=0;i<s.length;i++)v.setUint8(offset+i,s.charCodeAt(i))};
 str(0,"RIFF");v.setUint32(4,36+length*2,true);str(8,"WAVE");str(12,"fmt ");v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,"data");v.setUint32(40,length*2,true);
 for(let i=0;i<length;i++){const at=i*sourceRate/16000,base=Math.floor(at),f=at-base,val=(samples[base]||0)*(1-f)+(samples[base+1]||0)*f;v.setInt16(44+i*2,Math.max(-1,Math.min(1,val))*32767,true)}
 return new Blob([buffer],{type:"audio/wav"});
}
function setupMic(mic,q,hint,vs){
 mic.disabled=!vs.recognition_ready;
 mic.addEventListener("click",async()=>{
 if(stopRecording){stopRecording(true);return}
 let stream,ctx,processor,source,silence,timer,chunks=[],stopped=false;
 try{
 if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia)throw Error("Allow microphone access in your browser.");
 mic.disabled=true;stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1},video:false});if(!mic.isConnected){stream.getTracks().forEach(t=>t.stop());return}ctx=new AudioContext();await ctx.resume();source=ctx.createMediaStreamSource(stream);processor=ctx.createScriptProcessor(4096,1,1);silence=ctx.createGain();silence.gain.value=0;source.connect(processor);processor.connect(silence);silence.connect(ctx.destination);
 processor.onaudioprocess=e=>chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
 mic.disabled=false;mic.replaceChildren("Stop");mic.setAttribute("aria-label","Stop recording");mic.classList.add("recording");hint.textContent="Recording… Up to 40 seconds.";
 stopRecording=async(send=false)=>{if(stopped)return;stopped=true;clearTimeout(timer);stopRecording=null;processor.disconnect();source.disconnect();silence.disconnect();stream.getTracks().forEach(t=>t.stop());const rate=ctx.sampleRate;await ctx.close();mic.replaceChildren(icon("mic"));mic.setAttribute("aria-label","Record question");mic.classList.remove("recording");hint.textContent="";if(!send)return;
 mic.disabled=true;hint.textContent="Transcribing your question…";try{const size=chunks.reduce((n,c)=>n+c.length,0),samples=new Float32Array(size);let i=0;for(const c of chunks){samples.set(c,i);i+=c.length}const data=new FormData();data.append("audio",wavBlob(samples,rate),"question.wav");const r=await api("/voice/transcribe",{method:"POST",body:data});q.value=r.text||"";q.oninput();hint.textContent=r.text?"Review your question, then tap Ask.":"No speech recognized. Try again.";q.focus()}catch(err){hint.textContent=err.message;toast(err.message,true)}finally{mic.disabled=false;chunks=[]}};
 timer=setTimeout(()=>{if(stopRecording)stopRecording(true)},40000);
 }catch(err){mic.disabled=false;if(stream)stream.getTracks().forEach(t=>t.stop());if(ctx)ctx.close().catch(()=>{});hint.textContent=err.message;toast(err.message,true)}
 });
}
async function preview(id){const d=await api("/documents/"+id);const body=el("div");body.append(el("p",d.department+" · "+d.source_name+" · version "+d.version_number,"muted"));const a=el("a","Download original","secondary");a.href="/api/v1/documents/"+id+"/download";a.setAttribute("download","");body.append(a);d.excerpts.forEach(x=>{const n=el("div",null,"excerpt");n.append(el("strong",x.locator),el("div",x.text));body.append(n)});dialog(d.title,body)}
async function analyzeDocument(id){
 const d=await api("/documents/"+id+"/analysis");
 const body=el("div",null,"intelligence");
 body.append(el("p",d.source_name+" · v"+d.version,"muted"),el("p",d.notice,"notice-text"),el("h3","Extractive overview"));
 if(!d.overview.length)body.append(el("p","No meaningful source passages were extracted.","empty"));
 for(const x of d.overview){const c=el("div",null,"analysis-excerpt");c.append(el("span",x.locator,"citation"),el("p",x.text));body.append(c)}
 body.append(el("h3","Detected PDF tables"));
 if(!d.tables.length)body.append(el("p","No ruled tables were detected (scanned and complex layouts may require manual review).","muted"));
 for(const t of d.tables){const section=el("section",null,"analysis-table");section.append(el("h4","Page "+t.page+" · Table "+t.table),el("p",t.header_from_pdf?"Headers detected in first row":"Generic column labels; original row order preserved","citation"));
 table(section,["PDF row",...t.headers],t.rows.map(r=>[r.row,...r.cells]));body.append(section)}
 for(const warning of d.warnings||[])body.append(el("p",warning,"warning"));
 dialog("Analyze · "+d.title,body)
}
function compareDocuments(items){
 const form=el("form",null,"intelligence"),[dl,docs]=select("Select two or three documents",items.map(d=>({label:d.title+" · "+d.source_name,value:String(d.id)})),[],true);
 const [ql,q]=input("Comparison question","text","",true);q.placeholder="e.g. annual leave days";q.maxLength=500;
 const selectedLabel=el("p","Compare source passages side by side. No inferred conclusions.","muted"), submit=el("button","Compare documents","primary"),result=el("section");form.append(dl,ql,selectedLabel,submit,result);
 form.addEventListener("submit",async e=>{e.preventDefault();
 const ids=values(docs).map(Number);if(ids.length<2||ids.length>3){toast("Choose two or three documents.",true);return}
 submit.disabled=true;result.replaceChildren(el("p","Comparing authorized sources…","muted"));
 try{const data=await api("/documents/compare",{method:"POST",json:{document_ids:ids,question:q.value}});result.replaceChildren(el("p",data.notice,"notice-text"));const grid=el("div",null,"compare-grid");
 for(const doc of data.documents){const col=el("article",null,"compare-column");col.append(el("h3",doc.title),el("p",doc.source_name+" · v"+doc.version,"citation"));
 if(doc.evidence.length){for(const x of doc.evidence){col.append(highlighted(x.text,data.question),el("p",x.locator,"citation"))}}
 else{col.append(el("p","No exact evidence for this question.","muted"));for(const x of doc.related_evidence||[]){col.append(el("strong","Related context"),highlighted(x.text,data.question),el("p",x.locator,"citation"))}}
 grid.append(col)}result.append(grid)}catch(err){result.replaceChildren(el("p",err.message,"warning"))}finally{submit.disabled=false}
 });dialog("Compare documents",form)
}
async function renderLibrary(){
 const data=await getLibrary();if(page!=="library")return;content.replaceChildren();const head=pageHead("Library","Search, analyze or compare your authorized documents.");if(data.items.length>=2)head.append(button("Compare documents",()=>compareDocuments(data.items),"primary small"));const c=card();
 table(c,["Document","Department","Filename","Version","Actions"],data.items.map(d=>[d.title,d.department,d.source_name,d.version_number,actions(button("Ask this",()=>{selectedDoc=d.id;navigate("search")},"primary small"),button("Analyze",guarded(()=>analyzeDocument(d.id)),"secondary small"),button("Preview",guarded(()=>preview(d.id)),"secondary small"),button("Download",()=>{location.href="/api/v1/documents/"+d.id+"/download"}))]))
}
async function renderDashboard(){const d=await api("/admin/stats");if(page!=="dashboard")return;content.replaceChildren();pageHead("Workspace overview","Document coverage, access and indexing activity.");const grid=el("div",null,"grid");for(const [label,key] of [["Active documents","documents"],["Indexed chunks","indexed_chunks"],["Vector points","vector_points"],["Active users","users"],["Pending jobs","queued"],["Failed jobs","failed"],["Feedback entries","feedback"]]){const s=el("div",null,"stat");s.append(el("span",label),el("strong",d[key]));grid.append(s)}content.append(grid);const c=card("Data source breakdown");table(c,["Source type","Active documents"],d.sources.map(s=>[s.source_type,s.count]));const quick=card("Quick actions");quick.append(actions(button("Upload document",()=>navigate("documents"),"primary"),button("Review indexing",()=>navigate("jobs"),"secondary"),button("Manage access",()=>navigate("users"))));content.append(el("p","Demo workspace. Use sample documents only.","warning"))}
async function renderDocuments(){const [docs,gs]=await Promise.all([api("/admin/documents"),api("/admin/groups")]);if(page!=="documents")return;content.replaceChildren();pageHead("Documents","Add files, update versions and manage access.");const upload=card("Upload or replace a document");const form=el("form"),fields=el("div",null,"form-grid");const [ll,file]=input("File","file");file.accept=".pdf,.docx,.xlsx,.csv,.txt,.md";const [tl,title]=input("Document title");const [kl,key]=input("Stable source key (optional for new files)","text","",false);key.placeholder="Use the same key to create a new version";const [dl,dept]=input("Department","text","General");const [gl,groups]=select("Access groups",gs.items,["employee"],true);fields.append(ll,tl,kl,dl,gl);form.append(fields);const f=el("div",null,"form-actions");const sub=el("button","Queue indexing","primary");f.append(sub);form.append(f);upload.append(form);file.addEventListener("change",()=>{if(file.files[0]&&!title.value)title.value=file.files[0].name.replace(/\.[^.]+$/,"").replace(/[_-]/g," ")});form.addEventListener("submit",async e=>{e.preventDefault();sub.disabled=true;try{const data=new FormData();data.append("file",file.files[0]);data.append("title",title.value);data.append("department",dept.value);data.append("source_key",key.value);values(groups).forEach(g=>data.append("groups",g));const r=await api("/admin/documents",{method:"POST",body:data});toast("Indexing job #"+r.job_id+" queued.");navigate("jobs")}catch(err){toast(err.message,true)}finally{sub.disabled=false}});
 const c=card("Document registry");table(c,["Document / key","Department","Access groups","Version","State","Actions"],docs.items.map(d=>{const titleCell=el("div");titleCell.append(el("strong",d.title),el("div",d.source_key,"citation"));return [titleCell,d.department,d.groups.join(", "),d.version_number,pill(d.state),actions(button("New version",()=>{title.value=d.title;key.value=d.source_key;dept.value=d.department;Array.from(groups.options).forEach(o=>o.selected=d.groups.includes(o.value));upload.scrollIntoView({behavior:"smooth"})},"secondary small"),button("Access",()=>editAcl(d,gs.items)),button("History",()=>{const p=el("div");table(p,["Version","Filename","Indexed UTC"],d.versions.map(v=>[v.version_number,v.source_name,v.created_at]));dialog(d.title+" versions",p)}),button("Retire",guarded(async()=>{if(!confirm("Retire this document and remove it from search?"))return;await api("/admin/documents/"+d.id+"/retire",{method:"POST"});toast("Retired.");navigate("documents")}),"danger small"))]}))}
function editAcl(d,groups){const body=el("form"),[l,s]=select("Allowed groups",groups,d.groups,true);body.append(l,el("p","Changing access applies to subsequent searches and downloads.","muted"));const b=el("button","Save access","primary");body.append(b);body.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/documents/"+d.id+"/acl",{method:"PUT",json:{groups:values(s)}});$("#dialog").close();toast("Access updated.");navigate("documents")}catch(err){toast(err.message,true)}});dialog("Document access",body)}
async function renderJobs(){const d=await api("/admin/jobs");if(page!=="jobs")return;content.replaceChildren();const head=pageHead("Indexing","Track queued uploads and check any failures.");head.append(button("Refresh",()=>navigate("jobs"),"secondary"));const c=card();table(c,["Job","Document","Source","Status","Updated UTC","Result / error"],d.items.map(j=>["#"+j.id,j.title,j.source_type,pill(j.status),j.updated_at,j.error||(j.result_json?formatResult(j.result_json):"Waiting")]));if(d.items.some(x=>["queued","running"].includes(x.status))){clearInterval(timer);timer=setTimeout(()=>{if(page==="jobs")renderJobs().catch(e=>toast(e.message,true))},1300)}}
function formatResult(raw){try{const a=JSON.parse(raw);return "Version "+a.version+" · "+a.chunks+" chunks"+(a.duplicate?" · duplicate":"")}catch{return "Complete"}}
async function renderUsers(){const [data,gs]=await Promise.all([api("/admin/accounts"),api("/admin/groups")]);if(page!=="users")return;content.replaceChildren();pageHead("Users & access groups","Manage account roles and document-group memberships.");const group=card("Groups");const badges=el("div",null,"actions");gs.items.forEach(g=>badges.append(pill(g)));group.append(badges);const gf=el("form"),[gl,gn]=input("New group");const gsub=el("button","Create group","primary");gf.append(gl,el("div",null,"form-actions"));gf.lastChild.append(gsub);group.append(gf);gf.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/groups",{method:"POST",json:{name:gn.value}});toast("Group created.");navigate("users")}catch(err){toast(err.message,true)}});
 const user=card("Create account");const form=el("form"),fields=el("div",null,"form-grid");const [ul,u]=input("Username"),[pl,p]=input("Password (12+ characters)","password");p.minLength=12;p.autocomplete="new-password";const [rl,role]=select("Role",["employee","admin"],["employee"]);const [al,groups]=select("Groups",gs.items,["employee"],true);fields.append(ul,pl,rl,al);form.append(fields);const sub=el("button","Create account","primary");form.append(el("div",null,"form-actions"));form.lastChild.append(sub);user.append(form);form.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/accounts",{method:"POST",json:{username:u.value,password:p.value,role:role.value,groups:values(groups)}});toast("Account created.");navigate("users")}catch(err){toast(err.message,true)}});
 const c=card("Accounts");table(c,["Username","Role","Groups","Status","Actions"],data.items.map(x=>[x.username,pill(x.role),x.groups.join(", "),pill(x.active?"active":"inactive"),actions(button("Edit",()=>editUser(x,gs.items),"secondary small"),button("Reset password",()=>passwordReset(x)))]))}
function editUser(x,groups){const form=el("form"),[rl,r]=select("Role",["employee","admin"],[x.role]),[gl,g]=select("Memberships",groups,x.groups,true),l=el("label",null,"inline-label"),active=el("input");active.type="checkbox";active.checked=!!x.active;l.append(active,document.createTextNode("Account active"));form.append(rl,gl,l,el("p","Updating another user's role or groups revokes their current sessions.","muted"),el("button","Save changes","primary"));form.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/accounts/"+x.id,{method:"PUT",json:{role:r.value,groups:values(g),active:active.checked}});$("#dialog").close();toast("Account updated.");navigate("users")}catch(err){toast(err.message,true)}});dialog(x.username,form)}
function passwordReset(x){const form=el("form"),[l,p]=input("New password (12+ characters)","password");p.minLength=12;p.autocomplete="new-password";form.append(l,el("p","Existing sessions for this account will be revoked.","muted"),el("button","Reset password","primary"));form.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/accounts/"+x.id+"/reset",{method:"POST",json:{password:p.value}});$("#dialog").close();toast("Password reset.");if(x.id===me.id)showLogin();else navigate("users")}catch(err){toast(err.message,true)}});dialog("Reset "+x.username+" password",form)}
async function renderAudit(){const data=await api("/admin/audit");if(page!=="audit")return;content.replaceChildren();pageHead("Audit log","Operational event metadata. Search text and document contents stay out of this log.");const c=card();table(c,["Time UTC","Actor","Event","Target","Outcome"],data.items.map(x=>[x.created_at,x.actor,x.event,x.target,pill(x.outcome)]))}
(async()=>{try{showApp(await api("/me"))}catch{showLogin()}})();
