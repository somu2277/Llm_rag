"use strict";
const $=s=>document.querySelector(s);
const content=$("#content"); let me=null, page="search", timer=null, toastTimer=null, selectedDoc=null, currentAudio=null, stopRecording=null;
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==null&&text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
const button=(text,action,cls="ghost small")=>{const b=el("button",text,cls);b.type="button";b.addEventListener("click",action);return b};
const pill=v=>el("span",String(v),"pill "+String(v).toLowerCase().replace(/[^a-z-]/g,""));
function toast(message,error=false){const t=$("#toast");t.textContent=message;t.classList.add("show");t.style.background=error?"#923c33":"#173c46";clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove("show"),3500)}
async function api(route,options={}){
 const method=options.method||"GET",headers={...(options.headers||{})};
 if(me&&method!=="GET")headers["X-CSRF-Token"]=me.csrf;
 if(options.json!==undefined){headers["Content-Type"]="application/json";options.body=JSON.stringify(options.json)}
 const res=await fetch("/api/v1"+route,{...options,method,headers,credentials:"same-origin"});
 const data=await res.json().catch(()=>({detail:"Invalid server response."}));
 if(!res.ok){if(res.status===401&&route!=="/auth/login"){showLogin();}throw Error(typeof data.detail==="string"?data.detail:"Request failed ("+res.status+").")}
 return data;
}
function showLogin(){if(stopRecording)stopRecording();if(currentAudio)currentAudio.pause();me=null;clearInterval(timer);$("#app").classList.add("hidden");$("#login").classList.remove("hidden");$("#login-password").value=""}
function showApp(person){me=person;$("#login").classList.add("hidden");$("#app").classList.remove("hidden");$("#identity").textContent=person.username+" · "+person.role;document.querySelectorAll(".admin-only").forEach(x=>x.classList.toggle("hidden",person.role!=="admin"));navigate("search")}
$("#login-form").addEventListener("submit",async e=>{e.preventDefault();$("#login-error").textContent="";const b=e.target.querySelector("button");b.disabled=true;try{showApp(await api("/auth/login",{method:"POST",json:{username:$("#login-user").value,password:$("#login-password").value}}))}catch(err){$("#login-error").textContent=err.message}finally{b.disabled=false}});
$("#logout").addEventListener("click",async()=>{try{await api("/auth/logout",{method:"POST"});showLogin()}catch(e){toast(e.message,true)}});
$("#menu-button").addEventListener("click",()=>$(".sidebar").classList.toggle("open"));
$("#nav").addEventListener("click",e=>{const b=e.target.closest("button[data-page]");if(b)navigate(b.dataset.page)});
$("#dialog-close").addEventListener("click",()=>$("#dialog").close());
function dialog(title,body){$("#dialog-title").textContent=title;$("#dialog-body").replaceChildren(body);if(!$("#dialog").open)$("#dialog").showModal()}
function pageHead(title,subtitle){const wrap=el("div",null,"page-head");const info=el("div");info.append(el("h1",title),el("p",subtitle));wrap.append(info);content.append(wrap);return wrap}
function card(title){const c=el("section",null,"card");if(title)c.append(el("h2",title));content.append(c);return c}
function loading(){content.replaceChildren(el("div","Loading…","empty"))}
function table(parent,headers,rows){const wrap=el("div",null,"table-wrap"),t=el("table"),head=el("thead"),hr=el("tr");headers.forEach(h=>hr.append(el("th",h)));head.append(hr);const body=el("tbody");rows.forEach(row=>{const tr=el("tr");row.forEach(value=>{const td=el("td");if(value instanceof Node)td.append(value);else td.textContent=value??"—";tr.append(td)});body.append(tr)});t.append(head,body);wrap.append(t);parent.append(wrap);if(!rows.length)parent.append(el("p","No records yet.","muted"))}
function input(label,type="text",value="",required=true){const l=el("label",label);const i=el("input");i.type=type;i.value=value;i.required=required;l.append(i);return [l,i]}
function select(label,options,selected=[],multi=false){const l=el("label",label),s=el("select");s.multiple=multi;s.required=multi;for(const item of options){const o=el("option",typeof item==="string"?item:item.label);o.value=typeof item==="string"?item:item.value;if(selected.includes(o.value))o.selected=true;s.append(o)}l.append(s);return [l,s]}
const values=s=>Array.from(s.selectedOptions).map(x=>x.value);
function actions(...buttons){const d=el("div",null,"actions");d.append(...buttons);return d}
function guarded(fn){return async(...args)=>{try{await fn(...args)}catch(e){toast(e.message,true)}}}
async function navigate(which){if(stopRecording)stopRecording();if(currentAudio)currentAudio.pause();clearInterval(timer);page=which;$(".sidebar").classList.remove("open");document.querySelectorAll("[data-page]").forEach(x=>x.classList.toggle("active",x.dataset.page===which));$("#crumb").textContent=({search:"Knowledge search",library:"Knowledge library",dashboard:"Admin overview",documents:"Manage documents",jobs:"Ingestion jobs",users:"Users and groups",audit:"Audit log"})[which];loading();try{await ({search:renderSearch,library:renderLibrary,dashboard:renderDashboard,documents:renderDocuments,jobs:renderJobs,users:renderUsers,audit:renderAudit})[which]()}catch(e){content.replaceChildren(el("p",e.message,"warning"))}content.focus({preventScroll:true})}
async function renderSearch(){
 const [lib,vs]=await Promise.all([api("/documents"),api("/voice/status")]);if(page!=="search")return;
 content.replaceChildren();const hero=el("section",null,"search-hero");
 const tool=el("div",null,"pdf-toolbar");
 tool.append(el("span","LOCAL VECTOR SEARCH · NO LLM","tag"));
 if(me.role==="admin")tool.append(button("＋ Upload PDF",guarded(quickPdfUpload),"primary small"));
 hero.append(tool,el("h1","Ask your documents"),el("p","Upload a PDF, select it, ask by text or voice, and retrieve exact page-cited evidence."));
 const form=el("form"),row=el("div",null,"search-row"),q=el("input");
 q.placeholder="Ask a question about your PDF…";q.required=true;q.maxLength=500;q.setAttribute("aria-label","Search question");
 const submit=el("button","Search documents","primary");row.append(q,submit);
 const [sl,source]=select("Search source",[{label:"All my authorized documents",value:""},...lib.items.map(x=>({label:x.title+" · "+x.source_name,value:String(x.id)}))],[selectedDoc?String(selectedDoc):""]);sl.classList.add("query-source");if(source.selectedIndex<0)source.value="";
 const filters=el("div",null,"filters");const [dl,department]=input("Department (optional)","text","",false);department.placeholder="e.g. HR";
 const [fl,type]=select("File type",[{label:"Any type",value:""},"pdf","docx","xlsx","csv","txt","md"],[""]);filters.append(dl,fl);
 form.append(sl,row,filters);
 const voiceBar=el("div",null,"voice-tools"),mic=button("🎙 Record question",()=>{},"voice-button"),hint=el("span",vs.recognition_ready?"Offline speech recognition ready":"Offline microphone: install the Vosk speech model first.","voice-indicator");
 const autoLabel=el("label",null,"inline-label"),auto=el("input");auto.type="checkbox";autoLabel.append(auto,document.createTextNode("Read answer automatically"));
 voiceBar.append(mic,autoLabel,hint);form.append(voiceBar);hero.append(form);
 setupMic(mic,q,hint,vs);
 const examples=el("div",null,"examples");["How many days of annual leave do I get?","Training credits hours","Severity one incident response minutes"].forEach(x=>examples.append(button(x,()=>{q.value=x;form.requestSubmit()},"")));hero.append(examples);
 content.append(hero);const results=el("section");results.append(el("div","Select a document or search your entire authorized knowledge base.","empty"));content.append(results);
 form.addEventListener("submit",async e=>{e.preventDefault();submit.disabled=true;results.replaceChildren(el("div","Searching the local Qdrant vector index and keyword index…","empty"));try{
 const result=await api("/search",{method:"POST",json:{question:q.value,department:department.value||null,file_type:type.value||null,document_id:source.value?Number(source.value):null,limit:5}});
 results.replaceChildren(el("p",result.message,"result-status"));
 if(!result.evidence.length){results.append(el("div","No supported evidence found in your accessible sources.","empty"));if(auto.checked)await speakText("No supporting evidence found.");}
 else{for(const item of result.evidence){const c=el("article",null,"card"),head=el("div",null,"result-head");head.append(el("h3",item.title),pill(item.department||"Document"));c.append(head,el("p",item.text,"quote"));
 const foot=el("div",null,"result-foot");foot.append(el("div",item.source_name+" · "+item.locator+" · version "+item.version,"citation"),
 actions(button("🔊 Read answer",guarded(()=>speakText(item.text)),"primary small"),button("Open source",guarded(()=>preview(item.document_id)),"secondary small"),button("Useful",guarded(async()=>{await api("/feedback",{method:"POST",json:{document_id:item.document_id,useful:true}});toast("Feedback saved.")})),button("Not useful",guarded(async()=>{await api("/feedback",{method:"POST",json:{document_id:item.document_id,useful:false}});toast("Feedback saved.")}))));
 c.append(foot);results.append(c)}
 if(auto.checked)await speakText(result.evidence[0].text);
 }}catch(err){results.replaceChildren(el("p",err.message,"warning"))}finally{submit.disabled=false}})
}
async function quickPdfUpload(){
 const gs=await api("/admin/groups"), form=el("form");
 const [fl,file]=input("Choose PDF","file");file.accept=".pdf";
 const [tl,title]=input("Document title");
 const [dl,dept]=input("Department","text","General");
 const [gl,groups]=select("Authorized groups",gs.items,["employee"],true);
 form.append(fl,tl,dl,gl,el("p","Text or scanned PDF. Scanned pages need locally installed Tesseract OCR. Access groups control who can search this PDF.","muted"));
 const sub=el("button","Upload, index & ask","primary");form.append(sub);
 file.addEventListener("change",()=>{if(file.files[0]&&!title.value)title.value=file.files[0].name.replace(/\.pdf$/i,"")});
 form.addEventListener("submit",async e=>{e.preventDefault();sub.disabled=true;try{
 const data=new FormData();data.append("file",file.files[0]);data.append("title",title.value);data.append("department",dept.value);data.append("source_key","pdf:"+crypto.randomUUID());values(groups).forEach(g=>data.append("groups",g));
 const r=await api("/admin/documents",{method:"POST",body:data});sub.textContent="Indexing PDF…";
 for(let i=0;i<30;i++){await new Promise(resolve=>setTimeout(resolve,1000));const jobs=await api("/admin/jobs");const job=jobs.items.find(j=>j.id===r.job_id);
 if(job&&job.status==="complete"){selectedDoc=JSON.parse(job.result_json).document_id;$("#dialog").close();toast("PDF indexed in local vector database.");navigate("search");return}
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
 if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia)throw Error("Microphone access requires a local browser with microphone permission.");
 stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1},video:false});ctx=new AudioContext();await ctx.resume();source=ctx.createMediaStreamSource(stream);processor=ctx.createScriptProcessor(4096,1,1);silence=ctx.createGain();silence.gain.value=0;source.connect(processor);processor.connect(silence);silence.connect(ctx.destination);
 processor.onaudioprocess=e=>chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
 mic.textContent="■ Stop recording";mic.classList.add("recording");hint.textContent="Recording locally (maximum 40 seconds).";
 stopRecording=async(send=false)=>{if(stopped)return;stopped=true;clearTimeout(timer);stopRecording=null;processor.disconnect();source.disconnect();silence.disconnect();stream.getTracks().forEach(t=>t.stop());const rate=ctx.sampleRate;await ctx.close();mic.textContent="🎙 Record question";mic.classList.remove("recording");hint.textContent="Offline speech recognition ready";if(!send)return;
 mic.disabled=true;hint.textContent="Transcribing on this computer…";try{const size=chunks.reduce((n,c)=>n+c.length,0),samples=new Float32Array(size);let i=0;for(const c of chunks){samples.set(c,i);i+=c.length}const data=new FormData();data.append("audio",wavBlob(samples,rate),"question.wav");const r=await api("/voice/transcribe",{method:"POST",body:data});q.value=r.text||"";hint.textContent=r.text?"Review transcript, then search.":"No speech recognized. Try again.";q.focus()}catch(err){hint.textContent=err.message;toast(err.message,true)}finally{mic.disabled=false;chunks=[]}};
 timer=setTimeout(()=>{if(stopRecording)stopRecording(true)},40000);
 }catch(err){if(stream)stream.getTracks().forEach(t=>t.stop());if(ctx)ctx.close().catch(()=>{});hint.textContent=err.message;toast(err.message,true)}
 });
}
async function preview(id){const d=await api("/documents/"+id);const body=el("div");body.append(el("p",d.department+" · "+d.source_name+" · version "+d.version_number,"muted"));const a=el("a","Download original","secondary");a.href="/api/v1/documents/"+id+"/download";a.setAttribute("download","");body.append(a);d.excerpts.forEach(x=>{const n=el("div",null,"excerpt");n.append(el("strong",x.locator),el("div",x.text));body.append(n)});dialog(d.title,body)}
async function renderLibrary(){const data=await api("/documents");if(page!=="library")return;content.replaceChildren();pageHead("Knowledge library","Only documents permitted for your account are shown.");const c=card();table(c,["Document","Department","Type","Version","Actions"],data.items.map(d=>[d.title,d.department,d.source_name,d.version_number,actions(button("Ask this",()=>{selectedDoc=d.id;navigate("search")},"primary small"),button("Preview",guarded(()=>preview(d.id)),"secondary small"),button("Download",()=>{location.href="/api/v1/documents/"+d.id+"/download"}))]))}
async function renderDashboard(){const d=await api("/admin/stats");if(page!=="dashboard")return;content.replaceChildren();pageHead("Workspace overview","Manage your local enterprise knowledge engine.");const grid=el("div",null,"grid");for(const [label,key] of [["Active documents","documents"],["Indexed chunks","indexed_chunks"],["Vector points","vector_points"],["Active users","users"],["Pending jobs","queued"],["Failed jobs","failed"],["Feedback entries","feedback"]]){const s=el("div",null,"stat");s.append(el("span",label),el("strong",d[key]));grid.append(s)}content.append(grid);const c=card("Data source breakdown");table(c,["Source type","Active documents"],d.sources.map(s=>[s.source_type,s.count]));const quick=card("Quick actions");quick.append(actions(button("Upload document",()=>navigate("documents"),"primary"),button("Review indexing",()=>navigate("jobs"),"secondary"),button("Manage access",()=>navigate("users"))));content.append(el("p","Local enterprise workflow prototype. SSO, multi-host deployment and security review remain production prerequisites.","warning"))}
async function renderDocuments(){const [docs,gs]=await Promise.all([api("/admin/documents"),api("/admin/groups")]);if(page!=="documents")return;content.replaceChildren();pageHead("Manage documents","Upload new knowledge, publish versions, control access and retire obsolete sources.");const upload=card("Upload or replace a document");const form=el("form"),fields=el("div",null,"form-grid");const [ll,file]=input("File","file");file.accept=".pdf,.docx,.xlsx,.csv,.txt,.md";const [tl,title]=input("Document title");const [kl,key]=input("Stable source key (optional for new files)","text","",false);key.placeholder="Use the same key to create a new version";const [dl,dept]=input("Department","text","General");const [gl,groups]=select("Access groups",gs.items,["employee"],true);fields.append(ll,tl,kl,dl,gl);form.append(fields);const f=el("div",null,"form-actions");const sub=el("button","Queue indexing","primary");f.append(sub);form.append(f);upload.append(form);file.addEventListener("change",()=>{if(file.files[0]&&!title.value)title.value=file.files[0].name.replace(/\.[^.]+$/,"").replace(/[_-]/g," ")});form.addEventListener("submit",async e=>{e.preventDefault();sub.disabled=true;try{const data=new FormData();data.append("file",file.files[0]);data.append("title",title.value);data.append("department",dept.value);data.append("source_key",key.value);values(groups).forEach(g=>data.append("groups",g));const r=await api("/admin/documents",{method:"POST",body:data});toast("Indexing job #"+r.job_id+" queued.");navigate("jobs")}catch(err){toast(err.message,true)}finally{sub.disabled=false}});
 const c=card("Document registry");table(c,["Document / key","Department","Access groups","Version","State","Actions"],docs.items.map(d=>{const titleCell=el("div");titleCell.append(el("strong",d.title),el("div",d.source_key,"citation"));return [titleCell,d.department,d.groups.join(", "),d.version_number,pill(d.state),actions(button("New version",()=>{title.value=d.title;key.value=d.source_key;dept.value=d.department;Array.from(groups.options).forEach(o=>o.selected=d.groups.includes(o.value));upload.scrollIntoView({behavior:"smooth"})},"secondary small"),button("Access",()=>editAcl(d,gs.items)),button("History",()=>{const p=el("div");table(p,["Version","Filename","Indexed UTC"],d.versions.map(v=>[v.version_number,v.source_name,v.created_at]));dialog(d.title+" versions",p)}),button("Retire",guarded(async()=>{if(!confirm("Retire this document and remove it from search?"))return;await api("/admin/documents/"+d.id+"/retire",{method:"POST"});toast("Retired.");navigate("documents")}),"danger small"))]}))}
function editAcl(d,groups){const body=el("form"),[l,s]=select("Allowed groups",groups,d.groups,true);body.append(l,el("p","Changing access applies to subsequent searches and downloads.","muted"));const b=el("button","Save access","primary");body.append(b);body.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/documents/"+d.id+"/acl",{method:"PUT",json:{groups:values(s)}});$("#dialog").close();toast("Access updated.");navigate("documents")}catch(err){toast(err.message,true)}});dialog("Document access",body)}
async function renderJobs(){const d=await api("/admin/jobs");if(page!=="jobs")return;content.replaceChildren();const head=pageHead("Ingestion jobs","Persistent queue and index status. Pending jobs survive a local restart.");head.append(button("Refresh",()=>navigate("jobs"),"secondary"));const c=card();table(c,["Job","Document","Source","Status","Updated UTC","Result / error"],d.items.map(j=>["#"+j.id,j.title,j.source_type,pill(j.status),j.updated_at,j.error||(j.result_json?formatResult(j.result_json):"Waiting")]));if(d.items.some(x=>["queued","running"].includes(x.status))){clearInterval(timer);timer=setTimeout(()=>{if(page==="jobs")renderJobs().catch(e=>toast(e.message,true))},1300)}}
function formatResult(raw){try{const a=JSON.parse(raw);return "Version "+a.version+" · "+a.chunks+" chunks"+(a.duplicate?" · duplicate":"")}catch{return "Complete"}}
async function renderUsers(){const [data,gs]=await Promise.all([api("/admin/accounts"),api("/admin/groups")]);if(page!=="users")return;content.replaceChildren();pageHead("Users & access groups","Manage account roles and document-group memberships.");const group=card("Groups");const badges=el("div",null,"actions");gs.items.forEach(g=>badges.append(pill(g)));group.append(badges);const gf=el("form"),[gl,gn]=input("New group");const gsub=el("button","Create group","primary");gf.append(gl,el("div",null,"form-actions"));gf.lastChild.append(gsub);group.append(gf);gf.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/groups",{method:"POST",json:{name:gn.value}});toast("Group created.");navigate("users")}catch(err){toast(err.message,true)}});
 const user=card("Create account");const form=el("form"),fields=el("div",null,"form-grid");const [ul,u]=input("Username"),[pl,p]=input("Password (12+ characters)","password");p.minLength=12;p.autocomplete="new-password";const [rl,role]=select("Role",["employee","admin"],["employee"]);const [al,groups]=select("Groups",gs.items,["employee"],true);fields.append(ul,pl,rl,al);form.append(fields);const sub=el("button","Create account","primary");form.append(el("div",null,"form-actions"));form.lastChild.append(sub);user.append(form);form.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/accounts",{method:"POST",json:{username:u.value,password:p.value,role:role.value,groups:values(groups)}});toast("Account created.");navigate("users")}catch(err){toast(err.message,true)}});
 const c=card("Accounts");table(c,["Username","Role","Groups","Status","Actions"],data.items.map(x=>[x.username,pill(x.role),x.groups.join(", "),pill(x.active?"active":"inactive"),actions(button("Edit",()=>editUser(x,gs.items),"secondary small"),button("Reset password",()=>passwordReset(x)))]))}
function editUser(x,groups){const form=el("form"),[rl,r]=select("Role",["employee","admin"],[x.role]),[gl,g]=select("Memberships",groups,x.groups,true),l=el("label",null,"inline-label"),active=el("input");active.type="checkbox";active.checked=!!x.active;l.append(active,document.createTextNode("Account active"));form.append(rl,gl,l,el("p","Updating another user's role or groups revokes their current sessions.","muted"),el("button","Save changes","primary"));form.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/accounts/"+x.id,{method:"PUT",json:{role:r.value,groups:values(g),active:active.checked}});$("#dialog").close();toast("Account updated.");navigate("users")}catch(err){toast(err.message,true)}});dialog(x.username,form)}
function passwordReset(x){const form=el("form"),[l,p]=input("New password (12+ characters)","password");p.minLength=12;p.autocomplete="new-password";form.append(l,el("p","Existing sessions for this account will be revoked.","muted"),el("button","Reset password","primary"));form.addEventListener("submit",async e=>{e.preventDefault();try{await api("/admin/accounts/"+x.id+"/reset",{method:"POST",json:{password:p.value}});$("#dialog").close();toast("Password reset.");if(x.id===me.id)showLogin();else navigate("users")}catch(err){toast(err.message,true)}});dialog("Reset "+x.username+" password",form)}
async function renderAudit(){const data=await api("/admin/audit");if(page!=="audit")return;content.replaceChildren();pageHead("Audit log","Operational event metadata. Search phrases and document text are not logged.");const c=card();table(c,["Time UTC","Actor","Event","Target","Outcome"],data.items.map(x=>[x.created_at,x.actor,x.event,x.target,pill(x.outcome)]))}
(async()=>{try{showApp(await api("/me"))}catch{showLogin()}})();
