"""Pure local information retrieval: lexical search, TF-IDF and exact evidence."""
from collections import Counter
from math import log, sqrt
import re
from .database import connect
from .assist import correct, passages, related
from .vectors import query_ids,semantic_query
from . import semantic

STOP = set("a an the is are was were be been being of to in on at for by and or with that this it its i me my you your we our us they their what which who when where how much many do does did can could would should will get have has had available allowance company companies tell please about explain describe define give show".split())
SYNONYMS = [
    {"pto", "leave"}, {"annual", "yearly"},
    {"reimbursement", "reimburse", "expense"},
    {"deadline", "within", "due"},
    {"days", "day"}, {"minutes", "minute"},
    {"respond", "response"}, {"incident", "ticket"},
    {"severity", "priority"},
]


def words(s):
    return re.findall(r"[^\W_]+", s.casefold(), flags=re.UNICODE)


def concepts(question):
    terms = []
    for term in words(question):
        if term in STOP or len(term) < 2 and not term.isdigit():
            continue
        if term not in terms:
            terms.append(term)
    result = []
    for t in terms[:20]:
        variants = next((set(g) for g in SYNONYMS if t in g), {t})
        if len(t) > 3 and t.endswith("s"):
            variants.add(t[:-1])
        if len(t) > 2:
            variants.add(t + "s")
        result.append(variants)
    return result


def match_query(groups):
    # Only our tokenized words can reach FTS grammar. The SQL itself is bound.
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in sorted(set().union(*groups))) if groups else ""


def _tfidf_scores(question, docs):
    # Implement the standard weighted term/cosine calculation directly.
    counts = [Counter(words(doc)) for doc in docs]
    q = Counter(words(question))
    n = len(counts)
    vocabulary = set(q).union(*(set(c) for c in counts))
    idf = {t: log((1 + n) / (1 + sum(t in c for c in counts))) + 1 for t in vocabulary}
    def vec(count):
        return {t: value * idf[t] for t, value in count.items()}
    qv = vec(q)
    qnorm = sqrt(sum(x*x for x in qv.values()))
    scores = []
    for count in counts:
        dv = vec(count)
        norm = sqrt(sum(x*x for x in dv.values()))
        scores.append(sum(v * dv.get(t, 0) for t, v in qv.items()) / (norm*qnorm) if norm*qnorm else 0)
    return scores


def _support(text, title, query_concepts):
    sentence_tokens = set(words(text))
    all_tokens = sentence_tokens | set(words(title))
    matched = sum(bool(variants & all_tokens) for variants in query_concepts)
    direct = sum(bool(variants & sentence_tokens) for variants in query_concepts)
    # Conservative extraction gate: require every important concept and
    # direct sentence-level evidence, rather than inventing an answer.
    return matched == len(query_concepts) and direct >= max(1, (len(query_concepts)+1)//2)


def search(db_path, question, *, groups, limit=5, department=None, file_type=None, document_id=None, autocorrect=True, contextual=False):
    q = question.strip()
    if not q or len(q) > 500:
        raise ValueError("Question must contain 1–500 characters.")
    group_names = sorted({g for g in groups if g})
    query_concepts = concepts(q)
    if not group_names or not query_concepts:
        return {"status": "insufficient_evidence", "evidence": [], "message": "No supporting passage found."}
    expr = match_query(query_concepts)
    placeholders = ",".join("?" for _ in group_names)
    # Only allow currently authorized active chunk IDs, before vector retrieval.
    fields="""c.id,c.text,c.locator,d.id document_id,d.title,v.version_number,
        v.source_name,d.department,d.source_type"""
    joins="""FROM chunks c JOIN versions v ON v.id=c.version_id
        JOIN documents d ON d.id=v.document_id"""
    where=f"""d.state='active' AND d.active_version_id=v.id
      AND EXISTS(SELECT 1 FROM document_acl a WHERE a.document_id=d.id AND a.group_name IN ({placeholders}))"""
    params=list(group_names)
    if department:where+=" AND d.department=?";params.append(department)
    if file_type:where+=" AND lower(v.source_name) LIKE ?";params.append("%."+file_type.lower().lstrip("."))
    if document_id is not None:where+=" AND d.id=?";params.append(document_id)
    expanded=" ".join(sorted(set().union(*query_concepts)))
    with connect(db_path) as db:
        allowed={r[0] for r in db.execute(f"SELECT c.id {joins} WHERE {where}",params)}
        lexical=list(db.execute(f"""SELECT {fields},bm25(chunk_fts,2.0,1.0) score
          FROM chunk_fts JOIN chunks c ON c.id=chunk_fts.rowid JOIN versions v ON v.id=c.version_id
          JOIN documents d ON d.id=v.document_id WHERE chunk_fts MATCH ? AND {where}
          ORDER BY score ASC,c.id ASC LIMIT 50""",[expr,*params]))
    vector=query_ids(db_path,expanded,allowed,limit=50)
    dense,semantic_active=semantic_query(db_path,q,allowed,limit=50)
    dense_ids=[i for i,_ in dense]
    lexical_ids=[r["id"] for r in lexical]
    lrank={i:p for p,i in enumerate(lexical_ids,1)}
    vrank={i:p for p,i in enumerate(vector,1)}
    drank={i:p for p,i in enumerate(dense_ids,1)}
    ids=sorted(set(lexical_ids+vector+dense_ids),key=lambda i:(-(1/(60+lrank[i]) if i in lrank else 0)-(1/(60+vrank[i]) if i in vrank else 0)-(1/(60+drank[i]) if i in drank else 0),i))
    if not ids:return {"status":"insufficient_evidence","evidence":[],"message":"No supporting passage found."}
    with connect(db_path) as db:
        marks=",".join("?" for _ in ids)
        current={r["id"]:r for r in db.execute(f"SELECT {fields} {joins} WHERE {where} AND c.id IN ({marks})",[*params,*ids])}
    rows=[current[i] for i in ids if i in current]
    if not rows:
        return {"status":"insufficient_evidence","evidence":[],"message":"No supporting passage found."}
    expanded = " ".join(sorted(set().union(*query_concepts)))
    cosine = _tfidf_scores(expanded, [r["title"]+" "+r["text"] for r in rows])
    cosine_order = sorted(range(len(rows)), key=lambda i:(-cosine[i], rows[i]["id"]))
    cosine_rank = {i:rank for rank,i in enumerate(cosine_order,1)}
    order = sorted(range(len(rows)),key=lambda i:(-(1/(60+i+1)+1/(60+cosine_rank[i])), rows[i]["id"]))
    evidence=[]
    seen=set()
    for i in order:
        row=rows[i]
        for sentence in passages(row["text"]):
            exact = sentence.strip()
            if not exact or not _support(exact,row["title"],query_concepts):
                continue
            key=(row["document_id"],row["version_number"],exact)
            if key in seen or any(e["document_id"]==row["document_id"] and
                                  e["locator"]==row["locator"] and e["text"].endswith("\n"+exact)
                                  for e in evidence):
                continue
            seen.add(key)
            evidence.append({"text":exact,"document_id":row["document_id"],"title":row["title"],"department":row["department"],"source_type":row["source_type"],"source_name":row["source_name"],"version":row["version_number"],"locator":row["locator"],"evidence_type":"direct","relevance_rank":len(evidence)+1})
            if len(evidence)>=min(max(limit,1),10):
                break
        if len(evidence)>=min(max(limit,1),10):
            break
    # Never override a successful original search. The retry uses exactly the same scope.
    if not evidence and autocorrect:
        revised = correct(q, [r for r in rows if r["id"] in lrank or r["id"] in vrank], concepts, STOP)
        if revised != q and len(revised) <= 500:
            retry = search(db_path, revised, groups=group_names, department=department,
                           file_type=file_type, document_id=document_id, limit=limit, autocorrect=False,contextual=contextual)
            if retry["evidence"]:
                retry["corrected_question"] = revised
                return retry
    suggestions = related([rows[i] for i in order], query_concepts, concepts, words)
    context_evidence=_adjacent_context(rows,evidence,query_concepts) if contextual and evidence else []
    nearby_evidence=[]
    if not evidence and semantic_active:
        nearby_evidence=_semantic_passages(q,rows,dense,limit)
    return {"suggestions":suggestions, "status":"matched" if evidence else "insufficient_evidence","answer_type":"extractive","retrieval":"qdrant_semantic_sparse_plus_bm25" if semantic_active else "qdrant_sparse_plus_bm25","semantic_active":semantic_active,"related_evidence":nearby_evidence,"context_evidence":context_evidence,"evidence":evidence,"message":"Relevant source passages. Verify context and policy exceptions." if evidence else "No passage supports all important query terms. Try a more specific search."}

def _semantic_passages(question,rows,dense,limit):
    """Contextual passages, never labeled as an exact answer or entailment."""
    try:
        import numpy as np
        enc=semantic.encoder()
        if enc is None:return []
        lookup={r["id"]:r for r in rows};candidates=[];seen=set()
        for cid,score in dense[:8]:
            if score<.45 or cid not in lookup:continue
            row=lookup[cid]
            for passage in passages(row["text"]):
                text=passage.strip()
                if len(text)<8 or len(text)>1800 or text in seen:continue
                seen.add(text);candidates.append((row,text))
                if len(candidates)>=30:break
            if len(candidates)>=30:break
        if not candidates:return []
        v=enc.encode([question]+[p[1] for p in candidates])
        scores=[float(np.dot(v[0],x)) for x in v[1:]]
        results=[]
        for i in sorted(range(len(candidates)),key=lambda j:-scores[j]):
            if scores[i]<.52:break
            row,text=candidates[i]
            results.append({"text":text,"document_id":row["document_id"],"title":row["title"],"department":row["department"],"source_name":row["source_name"],"version":row["version_number"],"locator":row["locator"],"match_type":"semantic_context"})
            if len(results)>=min(3,limit):break
        return results
    except Exception:return []

def _adjacent_context(rows,evidence,query_concepts):
    """Collect tightly anchored neighboring source sentences for broad explanations.
    Do not jump to another page, chunk, document, or unanchored topic."""
    result=[];known={(x["document_id"],x["version"],x["locator"],x["text"]) for x in evidence}
    for anchor in evidence:
        for row in rows:
            if row["document_id"]!=anchor["document_id"] or row["version_number"]!=anchor["version"] or row["locator"]!=anchor["locator"]:continue
            parts=list(passages(row["text"]))
            for i,part in enumerate(parts):
                if part.strip()!=anchor["text"]:continue
                for adjacent in parts[i+1:i+3]:
                    text=adjacent.strip()
                    key=(row["document_id"],row["version_number"],row["locator"],text)
                    if key in known:continue
                    # Pronoun/transition in immediately adjacent sentences, plus
                    # same source/chunk anchor, not semantic similarity alone.
                    linked=bool(re.match(r"^(?:It|They|This (?:method|system|process|approach|algorithm|technique|policy|feature|tool)|These|Such|For example|In addition|Additionally|However)\b",text,re.I))
                    if not linked or len(text)<18 or len(text)>700 or text.endswith("?"):break
                    known.add(key)
                    result.append({"text":text,"document_id":row["document_id"],"title":row["title"],"department":row["department"],"source_type":row["source_type"],"source_name":row["source_name"],"version":row["version_number"],"locator":row["locator"],"evidence_type":"adjacent_context","anchor_key":[anchor["document_id"],anchor["version"],anchor["locator"],anchor["text"]]})
                    if len(result)>=4:return result
                break
            if anchor["text"] in parts:break
    return result
