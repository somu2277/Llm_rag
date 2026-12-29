"""Persistent embedded Qdrant, using deterministic sparse lexical vectors (no model download)."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from math import sqrt,log1p
import hashlib,re,threading
from qdrant_client import QdrantClient,models
from .database import connect

COLLECTION="document_chunks_v1"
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
        return {"points":len(wanted),"updated":len(updates),"removed":len(removed)}

def delete_ids(db_path,ids):
    ids=list(ids)
    if not ids:return
    with client(db_path) as c:
        for i in range(0,len(ids),128):c.delete(COLLECTION,points_selector=models.PointIdsList(points=ids[i:i+128]),wait=True)

def query_ids(db_path,query,allowed,limit=50):
    if not allowed:return []
    v=sparse(query)
    if not v.indices:return []
    with client(db_path) as c:
        points=c.query_points(COLLECTION,query=v,using="lexical",query_filter=models.Filter(must=[models.HasIdCondition(has_id=list(allowed))]),limit=limit,with_payload=False).points
    return [int(p.id) for p in points if p.score>0]

def count(db_path):
    with client(db_path) as c:return c.count(COLLECTION,exact=True).count
