"""VaultSearch: loopback by default, or a single HTTPS Render demo host."""
import contextlib, hmac, os, re, sqlite3, threading, time
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, Request, Response, UploadFile, File, Form
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .database import settings,init_db,connect,audit
from .auth import COOKIE,SESSION_TTL,identity,sign_in,sign_out,create_account,hash_password,clean_groups,GROUP_RE
from .engine import queue_upload,process_one,accessible,acl_update,retire,safe_file
from .parsers import MAX_BYTES
from .retrieval import search
from .answering import retrieve_answer,compose_answer
from . import voice
from .vectors import reconcile,count as vector_count,semantic_index_status
from .intelligence import pdf_tables,extractive_overview

class Login(BaseModel):
    username:str=Field(min_length=3,max_length=40)
    password:str=Field(min_length=1,max_length=128)
class SearchBody(BaseModel):
    question:str=Field(min_length=1,max_length=500)
    autocorrect:bool=True
    department:str|None=Field(default=None,max_length=60)
    document_id:int|None=Field(default=None,gt=0)
    file_type:Literal["txt","md","pdf","docx","csv","xlsx"]|None=None
    limit:int=Field(default=5,ge=1,le=10)
class CompareBody(BaseModel):
    document_ids:list[int]=Field(min_length=2,max_length=3)
    question:str=Field(min_length=2,max_length=500)
class GroupsBody(BaseModel):
    groups:list[str]=Field(min_length=1,max_length=50)
class GroupBody(BaseModel):
    name:str=Field(min_length=1,max_length=40)
class AccountBody(GroupsBody):
    username:str=Field(min_length=3,max_length=40)
    password:str=Field(min_length=12,max_length=128)
    role:Literal["admin","employee"]="employee"
class AccountUpdate(GroupsBody):
    role:Literal["admin","employee"]
    active:bool=True
class PasswordUpdate(BaseModel):
    password:str=Field(min_length=12,max_length=128)
class SpeakBody(BaseModel):
    text:str=Field(min_length=1,max_length=2200)
class FeedbackBody(BaseModel):
    document_id:int
    useful:bool

def create_app(root=None,start_worker=True):
    hosted=os.environ.get("RENDER")=="true"
    hosts=["localhost","127.0.0.1","testserver"]
    if hosted:
        hostname=os.environ.get("RENDER_EXTERNAL_HOSTNAME","").lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.onrender\.com",hostname):
            raise RuntimeError("A valid RENDER_EXTERNAL_HOSTNAME is required.")
        hosts=[hostname]
    secure_cookie=hosted or os.environ.get("VAULTSEARCH_HTTPS")=="1"
    db,storage=settings(root)
    init_db(db)
    if hosted:
        # Only initialize a fresh database. Never reset existing passwords.
        password=os.environ.pop("VAULTSEARCH_ADMIN_PASSWORD","")
        # Explicit opt-in for a disposable demo only; never affects local/private
        # installations, existing accounts, or account creation/reset endpoints.
        demo_bootstrap=os.environ.get("VAULTSEARCH_DEMO_SHORT_ADMIN_PASSWORD")=="1"
        with connect(db) as conn:
            empty=conn.execute("SELECT 1 FROM accounts LIMIT 1").fetchone() is None
        if empty:
            minimum=8 if demo_bootstrap else 16
            if not minimum<=len(password.strip())<=128:
                raise RuntimeError(f"Set VAULTSEARCH_ADMIN_PASSWORD to a {minimum}-128 character secret.")
            create_account(db,"admin",password,"admin",["employee"],demo_bootstrap=demo_bootstrap)
        del password
    front=Path(__file__).resolve().parents[2]/"frontend"
    stop=threading.Event()
    def worker():
        while not stop.is_set():
            try:
                if not process_one(db,storage):stop.wait(.5)
            except sqlite3.Error:stop.wait(1)
            except Exception:stop.wait(1)
    @contextlib.asynccontextmanager
    async def lifespan(app):
        # Single-process development worker; resume incomplete work on restart.
        if start_worker:
            reconcile(db)
            with connect(db) as conn:
                conn.execute("UPDATE jobs SET status='queued',updated_at=CURRENT_TIMESTAMP WHERE status='running'")
            thread=threading.Thread(target=worker,daemon=True)
            thread.start()
        try:yield
        finally:
            stop.set()
            if start_worker:thread.join(timeout=5)

    app=FastAPI(title="VaultSearch Advanced",version="0.5.0",lifespan=lifespan,
                openapi_url=None if hosted else "/openapi.json")
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=hosts)
    app.mount("/assets",StaticFiles(directory=front),name="assets")

    @app.middleware("http")
    async def secured(request:Request,call_next):
        peer=request.client.host if request.client else ""
        if not hosted and peer not in {"127.0.0.1","::1","testclient"}:
            return JSONResponse({"detail":"Loopback development application only."},status_code=403)
        if request.method not in {"GET","HEAD","OPTIONS"}:
            origin=request.headers.get("origin")
            expected=f"https://{hostname}" if hosted else f"{request.url.scheme}://{request.url.netloc}"
            if (hosted or origin) and origin!=expected:
                return JSONResponse({"detail":"Cross-origin request rejected."},status_code=403)
            if request.headers.get("sec-fetch-site")=="cross-site":
                return JSONResponse({"detail":"Cross-site request rejected."},status_code=403)
        response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; img-src 'self' data:; media-src 'self' blob:"
        return response

    def current(request:Request):
        person=identity(db,request.cookies.get(COOKIE))
        if not person:raise HTTPException(401,"Sign in required.")
        return person
    def write(request:Request,person=Depends(current)):
        if not hmac.compare_digest(request.headers.get("x-csrf-token",""),person["csrf"]):
            raise HTTPException(403,"Invalid session CSRF token.")
        return person
    def admin(person=Depends(current)):
        if person["role"]!="admin":raise HTTPException(403,"Administrator access required.")
        return person
    def admin_write(person=Depends(write)):
        if person["role"]!="admin":raise HTTPException(403,"Administrator access required.")
        return person

    @app.get("/",response_class=HTMLResponse)
    def home():
        html=(front/"index.html").read_text(encoding="utf-8")
        if hosted:
            html=(html.replace("Use your local workspace credentials.","Use your workspace credentials.")
                      .replace("Demo accounts are created by the local operator CLI.",
                               "Temporary demo. Use sample documents only. Uploads may be lost after inactivity.")
                      .replace("Private local runtime","Hosted demo")
                      .replace("Local retrieval","Document retrieval"))
        return html
    @app.get("/health")
    def health():return {"status":"ok","mode":"render_demo" if hosted else "private_local","llm":False}
    @app.get("/ready")
    def ready():
        with connect(db) as conn:conn.execute("SELECT count(*) FROM chunk_fts").fetchone()
        return {"ready":True}
    @app.post("/api/v1/auth/login")
    def login(body:Login,response:Response):
        raw,status=sign_in(db,body.username,body.password)
        if status=="locked":raise HTTPException(429,"Too many attempts. Try again in 5 minutes.")
        if not raw:raise HTTPException(401,"Invalid username or password.")
        response.set_cookie(COOKIE,raw,httponly=True,samesite="strict",secure=secure_cookie,max_age=SESSION_TTL,path="/")
        return identity(db,raw)
    @app.post("/api/v1/auth/logout")
    def logout(request:Request,response:Response,person=Depends(write)):
        sign_out(db,request.cookies[COOKIE],person["id"])
        response.delete_cookie(COOKIE,path="/");return {"ok":True}
    @app.get("/api/v1/me")
    def me(person=Depends(current)):return person

    @app.post("/api/v1/search")
    def query(body:SearchBody,request:Request,person=Depends(write)):
        try:result=retrieve_answer(db,body.question,groups=person["groups"],department=body.department,file_type=body.file_type,limit=body.limit,document_id=body.document_id,autocorrect=body.autocorrect)
        except ValueError:raise HTTPException(422,"Enter a valid search question.")
        except Exception:raise HTTPException(503,"Local vector index unavailable. Restart the application to reconcile the index.")
        # Recheck current session and document permissions before serializing.
        live=identity(db,request.cookies.get(COOKIE))
        if not live:raise HTTPException(401,"Session ended.")
        with connect(db) as conn:
            def permitted(item):
                d=accessible(conn,item["document_id"],live["groups"])
                return d is not None and d["version_number"]==item["version"]
            checked=[item for item in result["evidence"] if permitted(item)]
            result["suggestions"]=[s["question"] for s in result.get("suggestions",[]) if permitted(s)]
            # Revalidate the anchor too: context is valid only beside currently authorized direct evidence.
            direct_keys={(i["document_id"],i["version"],i["locator"],i["text"]) for i in checked if i.get("evidence_type")!="adjacent_context"}
            checked=[i for i in checked if i.get("evidence_type")!="adjacent_context" or tuple(i.get("anchor_key",())) in direct_keys]
            coverage=result.pop("facet_coverage",None)
            result["answer"]=compose_answer(body.question,checked,coverage)
            for item in checked:item.pop("anchor_key",None)
            result["evidence"]=checked
            result["related_evidence"]=[item for item in result.get("related_evidence",[]) if permitted(item)]
            result["related_answer"]=compose_answer(body.question,result["related_evidence"])
            if result["related_answer"]:result["related_answer"]["mode"]="related_context"
            if not result["answer"]:
                result.pop("corrected_question",None)
                result["status"]="insufficient_evidence";result["message"]="No exact supporting passage. Related semantic matches are shown separately if available."
            audit(conn,live["id"],"search",None,result["status"])
        return result
    @app.get("/api/v1/voice/status")
    def voice_info(person=Depends(current)):return voice.voice_status()
    @app.post("/api/v1/voice/transcribe")
    async def transcribe(audio:UploadFile=File(...),person=Depends(write)):
        from starlette.concurrency import run_in_threadpool
        try:
            raw=await audio.read(voice.MAX_AUDIO+1)
            text=await run_in_threadpool(voice.transcribe,raw)
            return {"text":text,"offline":True}
        except ValueError as exc:raise HTTPException(422,str(exc))
        except RuntimeError as exc:raise HTTPException(503,str(exc))
        except Exception:raise HTTPException(503,"Local speech recognition could not initialize.")
        finally:await audio.close()
    @app.post("/api/v1/voice/speak")
    def speak(body:SpeakBody,person=Depends(write)):
        try:return Response(voice.synthesize(body.text),media_type="audio/wav",headers={"Cache-Control":"no-store"})
        except ValueError as exc:raise HTTPException(422,str(exc))
        except Exception:raise HTTPException(503,"Local text-to-speech voice unavailable. Check installed OS speech voices.")

    @app.get("/api/v1/documents")
    def list_docs(person=Depends(current),offset:int=0,limit:int=50):
        if offset<0 or not 1<=limit<=100:raise HTTPException(422,"Invalid page.")
        if not person["groups"]:return {"items":[]}
        marks=",".join("?" for _ in person["groups"])
        with connect(db) as conn:
            rows=conn.execute(f"""SELECT d.id,d.title,d.department,d.source_type,v.version_number,v.source_name,v.created_at
                FROM documents d JOIN versions v ON v.id=d.active_version_id WHERE d.state='active'
                AND EXISTS(SELECT 1 FROM document_acl a WHERE a.document_id=d.id AND a.group_name IN ({marks}))
                ORDER BY d.title,d.id LIMIT ? OFFSET ?""",(*person["groups"],limit,offset)).fetchall()
            return {"items":[dict(row) for row in rows]}
    @app.get("/api/v1/semantic/status")
    def semantic_info(person=Depends(current)):return semantic_index_status(db)

    # Declare the fixed compare route before the parameterized document route.
    @app.post("/api/v1/documents/compare")
    def compare(body:CompareBody,request:Request,person=Depends(write)):
        if not body.question.strip():raise HTTPException(422,"Enter a comparison question.")
        ids=list(dict.fromkeys(body.document_ids))
        if len(ids)<2 or any(i<=0 for i in ids):raise HTTPException(422,"Choose two or three different documents.")
        with connect(db) as conn:
            initial={i:accessible(conn,i,person["groups"]) for i in ids}
            if any(row is None for row in initial.values()):raise HTTPException(404,"Document not found.")
        results={}
        for doc_id in ids:
            try:results[doc_id]=search(db,body.question,groups=person["groups"],document_id=doc_id,limit=3)
            except Exception:raise HTTPException(503,"Comparison search unavailable.")
        live=identity(db,request.cookies.get(COOKIE))
        if not live:raise HTTPException(401,"Session ended.")
        output=[]
        with connect(db) as conn:
            for doc_id in ids:
                current=accessible(conn,doc_id,live["groups"])
                if not current or current["version_number"]!=initial[doc_id]["version_number"]:raise HTTPException(409,"Document or authorization changed. Retry comparison.")
                result=results[doc_id]
                def current_version(item):return item["document_id"]==doc_id and item["version"]==current["version_number"]
                exact=[x for x in result.get("evidence",[]) if current_version(x)]
                context=[x for x in result.get("related_evidence",[]) if current_version(x)]
                output.append({"document_id":doc_id,"title":current["title"],"source_name":current["source_name"],"version":current["version_number"],"evidence":exact,"related_evidence":context,"status":"matched" if exact else "insufficient_evidence"})
            audit(conn,live["id"],"document_compare")
        return {"question":body.question,"documents":output,"notice":"Side-by-side source evidence, not inferred differences or conclusions."}

    @app.get("/api/v1/documents/{doc_id}/analysis")
    def document_analysis(doc_id:int,request:Request,person=Depends(current)):
        with connect(db) as conn:
            row=accessible(conn,doc_id,person["groups"])
            if not row:raise HTTPException(404,"Document not found.")
            initial=dict(row)
            chunks=[dict(c) for c in conn.execute("SELECT locator,text FROM chunks WHERE version_id=? ORDER BY ordinal LIMIT 1000",(row["active_version_id"],))]
        overview=extractive_overview(chunks)
        tables={"tables":[],"warnings":[],"truncated":False}
        if initial["source_name"].lower().endswith(".pdf"):
            try:tables=pdf_tables(safe_file(storage,initial["storage_name"]).read_bytes())
            except Exception:tables["warnings"].append("Table extraction unavailable for this PDF.")
        live=identity(db,request.cookies.get(COOKIE))
        if not live:raise HTTPException(401,"Session ended.")
        with connect(db) as conn:
            current=accessible(conn,doc_id,live["groups"])
            if not current or current["version_number"]!=initial["version_number"]:raise HTTPException(409,"Document or authorization changed. Retry analysis.")
            audit(conn,live["id"],"document_analysis",doc_id)
        return {"document_id":doc_id,"title":initial["title"],"source_name":initial["source_name"],"version":initial["version_number"],"overview":overview,**tables,"notice":"Extractive overview and detected table cells. Verify against the cited original PDF."}

    @app.get("/api/v1/documents/{doc_id}")
    def doc_detail(doc_id:int,person=Depends(current)):
        with connect(db) as conn:
            row=accessible(conn,doc_id,person["groups"])
            if not row:raise HTTPException(404,"Document not found.")
            excerpts=[dict(c) for c in conn.execute("SELECT locator,text FROM chunks WHERE version_id=? ORDER BY ordinal LIMIT 100",(row["active_version_id"],))]
            audit(conn,person["id"],"preview",doc_id)
            return {**{k:row[k] for k in ("id","title","department","version_number","source_name","created_at")},"excerpts":excerpts}
    @app.get("/api/v1/documents/{doc_id}/download")
    def download(doc_id:int,person=Depends(current)):
        with connect(db) as conn:
            row=accessible(conn,doc_id,person["groups"])
            if not row:raise HTTPException(404,"Document not found.")
            try:path=safe_file(storage,row["storage_name"])
            except ValueError:raise HTTPException(404,"Original unavailable.")
            audit(conn,person["id"],"download",doc_id)
            return FileResponse(path,filename=row["source_name"],media_type="application/octet-stream")
    @app.post("/api/v1/feedback")
    def feedback(body:FeedbackBody,person=Depends(write)):
        with connect(db) as conn:
            if not accessible(conn,body.document_id,person["groups"]):raise HTTPException(404,"Document not found.")
            conn.execute("INSERT INTO feedback(actor_id,document_id,useful) VALUES (?,?,?)",(person["id"],body.document_id,int(body.useful)))
            audit(conn,person["id"],"feedback",body.document_id,"useful" if body.useful else "not_useful")
        return {"ok":True}

    @app.get("/api/v1/admin/stats")
    def stats(person=Depends(admin)):
        with connect(db) as conn:
            count=lambda query:conn.execute(query).fetchone()[0]
            return {"documents":count("SELECT count(*) FROM documents WHERE state='active'"),"vector_points":vector_count(db),"indexed_chunks":count("SELECT count(*) FROM chunk_fts"),"users":count("SELECT count(*) FROM accounts WHERE active=1"),"queued":count("SELECT count(*) FROM jobs WHERE status IN ('queued','running')"),"failed":count("SELECT count(*) FROM jobs WHERE status='failed'"),"feedback":count("SELECT count(*) FROM feedback"),"sources":[dict(r) for r in conn.execute("SELECT source_type, count(*) count FROM documents WHERE state='active' GROUP BY source_type")]}
    @app.get("/api/v1/admin/groups")
    def groups(person=Depends(admin)):
        with connect(db) as conn:return {"items":[r[0] for r in conn.execute("SELECT name FROM groups ORDER BY name")]}
    @app.post("/api/v1/admin/groups")
    def add_group(body:GroupBody,person=Depends(admin_write)):
        if not GROUP_RE.fullmatch(body.name):raise HTTPException(422,"Invalid group name.")
        try:
            with connect(db) as conn:
                conn.execute("INSERT INTO groups VALUES (?)",(body.name,));audit(conn,person["id"],"create_group",body.name)
        except sqlite3.IntegrityError:raise HTTPException(409,"Group already exists.")
        return {"ok":True}
    @app.get("/api/v1/admin/accounts")
    def accounts(person=Depends(admin)):
        with connect(db) as conn:
            return {"items":[{**dict(r),"groups":[g[0] for g in conn.execute("SELECT group_name FROM account_groups WHERE account_id=? ORDER BY group_name",(r["id"],))]} for r in conn.execute("SELECT id,username,role,active,created_at FROM accounts ORDER BY id LIMIT 200")]}
    @app.post("/api/v1/admin/accounts",status_code=201)
    def new_account(body:AccountBody,person=Depends(admin_write)):
        try:uid=create_account(db,body.username,body.password,body.role,body.groups,person["id"])
        except ValueError as exc:raise HTTPException(422,str(exc))
        except sqlite3.IntegrityError:raise HTTPException(409,"Username already exists.")
        return {"id":uid}
    @app.put("/api/v1/admin/accounts/{uid}")
    def update_account(uid:int,body:AccountUpdate,person=Depends(admin_write)):
        if uid==person["id"] and (not body.active or body.role!="admin"):raise HTTPException(409,"Cannot disable or demote your current admin account.")
        try:
            with connect(db) as conn:
                conn.execute("BEGIN IMMEDIATE")
                if not conn.execute("SELECT id FROM accounts WHERE id=?",(uid,)).fetchone():raise HTTPException(404,"Account not found.")
                gs=clean_groups(conn,body.groups)
                conn.execute("UPDATE accounts SET role=?,active=? WHERE id=?",(body.role,int(body.active),uid))
                conn.execute("DELETE FROM account_groups WHERE account_id=?",(uid,))
                conn.executemany("INSERT INTO account_groups VALUES (?,?)",[(uid,g) for g in gs])
                if uid!=person["id"]:conn.execute("DELETE FROM sessions WHERE account_id=?",(uid,))
                audit(conn,person["id"],"update_account",uid)
        except ValueError as exc:raise HTTPException(422,str(exc))
        return {"ok":True}
    @app.post("/api/v1/admin/accounts/{uid}/reset")
    def reset_password(uid:int,body:PasswordUpdate,person=Depends(admin_write)):
        hashed=hash_password(body.password)
        with connect(db) as conn:
            if not conn.execute("UPDATE accounts SET password_hash=? WHERE id=?",(hashed,uid)).rowcount:raise HTTPException(404,"Account not found.")
            conn.execute("DELETE FROM sessions WHERE account_id=?",(uid,));audit(conn,person["id"],"reset_password",uid)
        return {"ok":True}

    @app.get("/api/v1/admin/documents")
    def admin_docs(person=Depends(admin)):
        with connect(db) as conn:
            rows=conn.execute("""SELECT d.*,v.version_number,v.source_name,v.created_at FROM documents d LEFT JOIN versions v ON v.id=d.active_version_id ORDER BY d.id DESC LIMIT 200""").fetchall()
            return {"items":[{**dict(row),"groups":[g[0] for g in conn.execute("SELECT group_name FROM document_acl WHERE document_id=? ORDER BY group_name",(row["id"],))],"versions":[dict(v) for v in conn.execute("SELECT version_number,source_name,created_at FROM versions WHERE document_id=? ORDER BY version_number DESC",(row["id"],))]} for row in rows]}
    @app.post("/api/v1/admin/documents",status_code=202)
    async def upload(file:UploadFile=File(...),title:str=Form(...),source_key:str=Form(""),department:str=Form("General"),groups:list[str]=Form(...),person=Depends(admin_write)):
        try:
            raw=await file.read(MAX_BYTES+1)
            key=source_key.strip() or (file.filename or "untitled")
            job=queue_upload(db,storage,filename=file.filename or "",data=raw,key=key,title=title,department=department,groups=groups,actor=person["id"])
        except ValueError as exc:raise HTTPException(422,str(exc))
        except sqlite3.IntegrityError:raise HTTPException(409,"A job for this source is already queued or running.")
        finally:await file.close()
        return {"job_id":job,"status":"queued"}
    @app.put("/api/v1/admin/documents/{doc_id}/acl")
    def set_acl(doc_id:int,body:GroupsBody,person=Depends(admin_write)):
        try:
            if not acl_update(db,doc_id,body.groups,person["id"]):raise HTTPException(404,"Document not found.")
        except ValueError as exc:raise HTTPException(422,str(exc))
        return {"ok":True}
    @app.post("/api/v1/admin/documents/{doc_id}/retire")
    def retire_doc(doc_id:int,person=Depends(admin_write)):
        if not retire(db,doc_id,person["id"]):raise HTTPException(404,"Document not found.")
        return {"ok":True}
    @app.get("/api/v1/admin/jobs")
    def jobs(person=Depends(admin)):
        with connect(db) as conn:
            return {"items":[dict(r) for r in conn.execute("SELECT id,source_key,title,source_name,source_type,status,created_at,updated_at,result_json,error FROM jobs ORDER BY id DESC LIMIT 200")]}
    @app.get("/api/v1/admin/audit")
    def events(person=Depends(admin),limit:int=100):
        if not 1<=limit<=500:raise HTTPException(422,"Invalid limit.")
        with connect(db) as conn:
            return {"items":[dict(r) for r in conn.execute("SELECT e.id,coalesce(a.username,'system') actor,e.event,e.target,e.outcome,e.created_at FROM audit_events e LEFT JOIN accounts a ON a.id=e.actor_id ORDER BY e.id DESC LIMIT ?",(limit,))]}
    return app

app=create_app()
