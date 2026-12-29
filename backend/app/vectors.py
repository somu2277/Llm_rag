"""Persistent embedded Qdrant, using deterministic sparse lexical vectors (no model download)."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from math import sqrt,log1p
import hashlib,re,threading
from qdrant_client import QdrantClient,models
from .database import connect
from . import semantic

COLLECTION="document_chunks_v1"
DENSE_COLLECTION="document_semantic_minilm_v1"
LOCK=threading.RLock()

def sparse(text):
    terms=re.findall(r"[^\W_]+",text.casefold(),re.UNICODE)
    counts=Counter("w:"+t for t in terms)
    for word in terms:
        if len(word)>=4:
            padded="^"+word+"$"
            counts.update("g:"+padded[i:i+3] for i in range(len(padded)-2))
    out=Counter()
    for term,count in counts.items():
        index=int.from_bytes(hashlib.blake2s(term.encode(),digest_size=4).digest(),"big")
        out[index]+=log1p(count)*(1.0 if term.startswith("w:") else .25)
    norm=sqrt(sum(v*v for v in out.values())) or 1
    ids=sorted(out)
    return models.SparseVector(indices=ids,values=[out[i]/norm for i in ids])

@contextmanager
def client(db_path):
    path=Path(db_path).parent/"vectors"
    path.mkdir(parents=True,exist_ok=True)
    with LOCK:
        c=QdrantClient(path=str(path))
        try:
            if not c.collection_exists(COLLECTION):
                c.create_collection(COLLECTION,vectors_config={},sparse_vectors_config={"lexical":models.SparseVectorParams()})
            yield c
        finally:c.close()

def point(row):
    text=row["text"];v=sparse(row["title"]+" "+text)
    if not v.indices:return None
    return models.PointStruct(id=row["id"],vector={"lexical":v},payload={
      "document_id":row["document_id"],"version_id":row["version_id"],"locator":row["locator"],"title":row["title"],"text":text,
      "fingerprint":hashlib.sha256((row["title"]+"\0"+text+"\0"+row["locator"]).encode()).hexdigest()})

def upsert_rows(db_path,rows):
    points=[p for r in rows if (p:=point(r)) is not None]
    with client(db_path) as c:
        for i in range(0,len(points),128):
            c.upsert(COLLECTION,points[i:i+128],wait=True)
        # The optional semantic index is derived. A local encoder problem
        # cannot prevent publication of the verified lexical/source index.
        try:_dense_upsert(c,list(rows))
        except Exception:pass

def reconcile(db_path):
    # SQLite is authoritative. Synchronize derived vectors on startup/rebuild.
    # Orphan/old version points are removed; a failed publication is never exposed
    # even before cleanup because every query is prefiltered by active SQL IDs.
    with connect(db_path) as db:
        rows=[dict(r) for r in db.execute("""SELECT c.id,c.text,c.locator,c.version_id,d.id AS document_id,d.title
          FROM chunks c JOIN versions v ON v.id=c.version_id JOIN documents d ON d.id=v.document_id
          WHERE d.state='active' AND d.active_version_id=v.id""")]
    wanted={r["id"]:point(r) for r in rows};wanted={i:p for i,p in wanted.items() if p is not None}
    with client(db_path) as c:
        cursor=None;old={}
        while True:
            points,cursor=c.scroll(COLLECTION,offset=cursor,limit=256,with_payload=["fingerprint"],with_vectors=False)
            old.update({int(p.id):(p.payload or {}).get("fingerprint") for p in points})
            if cursor is None:break
        updates=[p for i,p in wanted.items() if old.get(i)!=p.payload["fingerprint"]]
        for i in range(0,len(updates),128):c.upsert(COLLECTION,updates[i:i+128],wait=True)
        removed=list(set(old)-set(wanted))
        for i in range(0,len(removed),128):c.delete(COLLECTION,points_selector=models.PointIdsList(points=removed[i:i+128]),wait=True)
        dense_count=0
        try:dense_count=_dense_reconcile(c,rows)
        except Exception:pass
        return {"points":len(wanted),"updated":len(updates),"removed":len(removed),"semantic_points":dense_count}

def delete_ids(db_path,ids):
    ids=list(ids)
    if not ids:return
    with client(db_path) as c:
        for i in range(0,len(ids),128):
            c.delete(COLLECTION,points_selector=models.PointIdsList(points=ids[i:i+128]),wait=True)
            if c.collection_exists(DENSE_COLLECTION):c.delete(DENSE_COLLECTION,points_selector=models.PointIdsList(points=ids[i:i+128]),wait=True)

def query_ids(db_path,query,allowed,limit=50):
    if not allowed:return []
    v=sparse(query)
    if not v.indices:return []
    with client(db_path) as c:
        points=c.query_points(COLLECTION,query=v,using="lexical",query_filter=models.Filter(must=[models.HasIdCondition(has_id=list(allowed))]),limit=limit,with_payload=False).points
    return [int(p.id) for p in points if p.score>0]

def count(db_path):
    with client(db_path) as c:return c.count(COLLECTION,exact=True).count

def _dense_fingerprint(row):
    return hashlib.sha256((semantic.MODEL_SHA256+"\0"+row["title"]+"\0"+row["text"]+"\0"+str(row["version_id"])).encode()).hexdigest()

def _dense_upsert(c,rows):
    enc=semantic.encoder()
    if enc is None:return 0
    if not c.collection_exists(DENSE_COLLECTION):
        c.create_collection(DENSE_COLLECTION,vectors_config=models.VectorParams(size=semantic.DIM,distance=models.Distance.COSINE))
    for i in range(0,len(rows),16):
        batch=rows[i:i+16]
        vectors=enc.encode([r["title"]+" "+r["text"] for r in batch])
        points=[models.PointStruct(id=r["id"],vector=v,payload={"fingerprint":_dense_fingerprint(r),"version_id":r["version_id"]}) for r,v in zip(batch,vectors)]
        if points:c.upsert(DENSE_COLLECTION,points,wait=True)
    return len(rows)

def _dense_reconcile(c,rows):
    if semantic.encoder() is None:return 0
    old={};cursor=None
    if c.collection_exists(DENSE_COLLECTION):
        while True:
            points,cursor=c.scroll(DENSE_COLLECTION,offset=cursor,limit=256,with_payload=["fingerprint"],with_vectors=False)
            old.update({int(p.id):(p.payload or {}).get("fingerprint") for p in points})
            if cursor is None:break
    wanted={r["id"]:r for r in rows}
    _dense_upsert(c,[r for r in rows if old.get(r["id"])!=_dense_fingerprint(r)])
    removed=list(set(old)-set(wanted))
    for i in range(0,len(removed),128):c.delete(DENSE_COLLECTION,points_selector=models.PointIdsList(points=removed[i:i+128]),wait=True)
    return c.count(DENSE_COLLECTION,exact=True).count

def semantic_query(db_path,query,allowed,limit=50):
    if not allowed:return [],False
    enc=semantic.encoder()
    if enc is None:return [],False
    try:
        vector=enc.encode([query])[0]
        with client(db_path) as c:
            if not c.collection_exists(DENSE_COLLECTION):return [],False
            points=c.query_points(DENSE_COLLECTION,query=vector,query_filter=models.Filter(must=[models.HasIdCondition(has_id=list(allowed))]),limit=limit,with_payload=False).points
        return [(int(p.id),float(p.score)) for p in points if p.score>=.30],True
    except Exception:return [],False

def semantic_index_status(db_path):
    status=semantic.status()
    if status["ready"]:
        try:
            with client(db_path) as c:
                status["points"]=c.count(DENSE_COLLECTION,exact=True).count if c.collection_exists(DENSE_COLLECTION) else 0
        except Exception:
            status.update(ready=False,mode="lexical",reason="Semantic index unavailable; restart or rebuild.")
    return status
