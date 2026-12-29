"""Versioned ingestion, ACL and documents. Only approved jobs can publish."""
import hashlib,json,uuid,sqlite3
from pathlib import Path
from .database import connect,audit
from .auth import clean_groups
from .parsers import extract,chunks,MAX_BYTES,SUPPORTED
from .vectors import upsert_rows, delete_ids

def store_bytes(storage,filename,data):
    suffix=Path(filename).suffix.lower()
    if suffix not in SUPPORTED:raise ValueError("Unsupported file type.")
    if not data or len(data)>MAX_BYTES:raise ValueError("Empty or oversized file.")
    name=uuid.uuid4().hex+suffix
    p=storage/name
    with p.open("xb") as f:f.write(data)
    try:p.chmod(0o600)
    except OSError:pass
    return name

def safe_file(storage,name):
    if Path(name).name!=name:raise ValueError("Invalid stored file.")
    p=(storage/name).resolve()
    if p.parent!=storage.resolve() or not p.is_file():raise ValueError("Stored file missing.")
    return p

def queue_upload(db_path,storage,*,filename,data,key,title,department,groups,actor,source_type="upload"):
    filename=Path(filename.replace("\\","/")).name
    if not filename or len(filename)>200 or any(ord(c)<32 for c in filename):raise ValueError("Invalid file name.")
    if not 1<=len(key)<=240 or not 1<=len(title.strip())<=120 or not 1<=len(department.strip())<=60:
        raise ValueError("Invalid source key, title or department.")
    stored=store_bytes(storage,filename,data)
    try:
        with connect(db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            gs=clean_groups(db,groups)
            old=db.execute("SELECT revision FROM documents WHERE source_key=?",(key,)).fetchone()
            job=db.execute("INSERT INTO jobs(source_key,title,department,source_name,storage_name,source_type,groups_json,expected_revision,actor_id) VALUES (?,?,?,?,?,?,?,?,?)",(key,title.strip(),department.strip(),filename,stored,source_type,json.dumps(gs),old["revision"] if old else None,actor)).lastrowid
            audit(db,actor,"queue_upload",job)
            return job
    except Exception:
        (storage/stored).unlink(missing_ok=True)
        raise

def publish_job(db_path,storage,job):
    path=safe_file(storage,job["storage_name"])
    raw=path.read_bytes()
    parsed=chunks(extract(Path(job["source_name"]),raw))
    digest=hashlib.sha256(raw).hexdigest()
    duplicate=False
    with connect(db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        doc=db.execute("SELECT * FROM documents WHERE source_key=?",(job["source_key"],)).fetchone()
        if (doc["revision"] if doc else None)!=job["expected_revision"]:
            raise ValueError("Document changed while indexing. Queue a new version.")
        if job["actor_id"] is not None:
            active=db.execute("SELECT id FROM accounts WHERE id=? AND role='admin' AND active=1",(job["actor_id"],)).fetchone()
            if not active:raise ValueError("Job owner no longer has upload permission.")
        groups=clean_groups(db,json.loads(job["groups_json"]))
        if doc:
            doc_id=doc["id"]
            current=db.execute("SELECT * FROM versions WHERE id=?",(doc["active_version_id"],)).fetchone()
            if current and current["sha256"]==digest and doc["state"]=="active" and doc["title"]==job["title"] and doc["department"]==job["department"]:
                old=[(r["text"],r["locator"]) for r in db.execute("SELECT text,locator FROM chunks WHERE version_id=? ORDER BY ordinal",(current["id"],))]
                duplicate=old==[(seg.text,seg.locator) for seg in parsed]
                version=current["version_number"] if duplicate else current["version_number"]+1
            else:
                version=db.execute("SELECT coalesce(max(version_number),0)+1 FROM versions WHERE document_id=?",(doc_id,)).fetchone()[0]
        else:
            doc_id=db.execute("INSERT INTO documents(source_key,title,department,source_type) VALUES (?,?,?,?)",(job["source_key"],job["title"],job["department"],job["source_type"])).lastrowid
            version=1
        old_ids=[]
        if not duplicate:
            vid=db.execute("INSERT INTO versions(document_id,version_number,sha256,source_name,storage_name) VALUES (?,?,?,?,?)",(doc_id,version,digest,job["source_name"],job["storage_name"])).lastrowid
            new_vectors=[]
            for ordinal,segment in enumerate(parsed,1):
                cid=db.execute("INSERT INTO chunks(version_id,ordinal,locator,text) VALUES (?,?,?,?)",(vid,ordinal,segment.locator,segment.text)).lastrowid
                db.execute("INSERT INTO chunk_fts(rowid,title,text) VALUES (?,?,?)",(cid,job["title"],segment.text))
                new_vectors.append({"id":cid,"version_id":vid,"document_id":doc_id,"title":job["title"],"locator":segment.locator,"text":segment.text})
            # Fail SQL publication if the vector upsert fails. Orphan vectors
            # are invisible until SQL marks their IDs active.
            upsert_rows(db_path,new_vectors)
            if doc and doc["active_version_id"]:
                old_ids=[r[0] for r in db.execute("SELECT id FROM chunks WHERE version_id=?",(doc["active_version_id"],))]
                db.execute("DELETE FROM chunk_fts WHERE rowid IN (SELECT id FROM chunks WHERE version_id=?)",(doc["active_version_id"],))
            db.execute("UPDATE documents SET active_version_id=?,title=?,department=?,state='active',source_type=? WHERE id=?",(vid,job["title"],job["department"],job["source_type"],doc_id))
        db.execute("DELETE FROM document_acl WHERE document_id=?",(doc_id,))
        db.executemany("INSERT INTO document_acl VALUES (?,?)",[(doc_id,g) for g in groups])
        db.execute("UPDATE documents SET revision=revision+1 WHERE id=?",(doc_id,))
        result={"document_id":doc_id,"version":version,"chunks":len(parsed),"duplicate":duplicate}
        db.execute("UPDATE jobs SET status='complete',result_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(json.dumps(result),job["id"]))
        audit(db,job["actor_id"],"index_complete",doc_id)
    if duplicate:path.unlink(missing_ok=True)
    try:delete_ids(db_path,old_ids)
    except Exception:pass # Startup reconciliation repairs stale vectors; SQL ACL excludes them.
    return result

def process_one(db_path,storage):
    with connect(db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if row is None:return False
        job=dict(row)
        db.execute("UPDATE jobs SET status='running',updated_at=CURRENT_TIMESTAMP WHERE id=?",(job["id"],))
    try:publish_job(db_path,storage,job)
    except Exception as exc:
        # No parser traceback, file path or document text in the browser.
        message=str(exc)[:180] if isinstance(exc,ValueError) and type(exc) is ValueError else "File could not be processed. Check format and limits."
        with connect(db_path) as db:
            db.execute("UPDATE jobs SET status='failed',error=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(message,job["id"]))
            audit(db,job["actor_id"],"index_failed",job["id"],"failed")
    return True

def accessible(db,document_id,groups):
    if not groups:return None
    marks=",".join("?" for _ in groups)
    return db.execute(f"""SELECT d.id,d.title,d.department,d.source_type,d.source_key,d.active_version_id,v.version_number,v.source_name,v.storage_name,v.created_at
      FROM documents d JOIN versions v ON v.id=d.active_version_id
      WHERE d.id=? AND d.state='active' AND EXISTS(SELECT 1 FROM document_acl a WHERE a.document_id=d.id AND a.group_name IN ({marks}))""",(document_id,*groups)).fetchone()

def acl_update(db_path,document_id,groups,actor):
    with connect(db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT id FROM documents WHERE id=?",(document_id,)).fetchone():return False
        gs=clean_groups(db,groups)
        db.execute("DELETE FROM document_acl WHERE document_id=?",(document_id,))
        db.executemany("INSERT INTO document_acl VALUES (?,?)",[(document_id,g) for g in gs])
        db.execute("UPDATE documents SET revision=revision+1 WHERE id=?",(document_id,))
        audit(db,actor,"acl_update",document_id);return True

def retire(db_path,document_id,actor):
    with connect(db_path) as db:
        db.execute("BEGIN IMMEDIATE")
        d=db.execute("SELECT id,active_version_id FROM documents WHERE id=?",(document_id,)).fetchone()
        if not d:return False
        db.execute("UPDATE documents SET state='retired',revision=revision+1 WHERE id=?",(document_id,))
        db.execute("DELETE FROM chunk_fts WHERE rowid IN (SELECT id FROM chunks WHERE version_id=?)",(d["active_version_id"],))
        ids=[r[0] for r in db.execute("SELECT id FROM chunks WHERE version_id=?",(d["active_version_id"],))]
        audit(db,actor,"retire",document_id)
    try:delete_ids(db_path,ids)
    except Exception:pass
    return True
