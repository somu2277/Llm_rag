"""Bounded question decomposition and source-grounded composition, without an LLM."""
import re
from .retrieval import search, concepts, words

FACET=re.compile(r"^(?:what|when|where|which|who|why|how|its|their|the\s+(?:time|space)\s+complexity|(?:time|space)\s+complexity|advantages|disadvantages|benefits|features|limitations|requirements|eligibility|examples|steps|uses|purpose|cost|duration)\b",re.I)
PREFIX=re.compile(r"^(?:what\s+(?:is|are)|define|describe|explain|tell me about|what does)\s+",re.I)
BROAD=re.compile(r"^(?:what\s+(?:is|are)|define|describe|explain|tell me about|how\s+does\b.*\bwork)",re.I)
NUMERIC_QUESTION=re.compile(r"\b(?:how many|how much|amount|price|duration|deadline|cost|rate|credits|hours|days|minutes|percent|percentage)\b",re.I)
NUMERIC_VALUE=re.compile(r"\b(\d[\d,]*(?:\.\d+)?)\s*(hours?|minutes?|days?|weeks?|months?|years?|credits?|percent|%|inr|usd|rupees?)\b",re.I)
VERB=r"is|are|was|were|has|have|works|requires|provides|supports|stores|finds|uses|returns|includes|reduces|increases|allows|helps|contains|runs|operates|processes|enables"
CLAUSE=re.compile(rf"^([\w][\w ._()/-]{{1,70}}?)\s+({VERB})\b(.*)$",re.I)
END=re.compile(r"[.!?]$")
ROW_KEY={"item","benefit","name","topic","category","employee","product","service","metric","feature","test"}

def evidence_key(item):
    return (item["document_id"],item["version"],item["locator"],item["text"])

def decompose(question):
    """Only split clear independent questions or familiar subject-linked subquestions."""
    source=question.strip()
    # Keep proper names and ordinary "X and Y" noun phrases intact.
    raw=re.split(r"\s*;\s*|(?<=\?)\s+(?=(?:what|how|why|when|where|which|who)\b)|\s+and\s+(?=(?:what|how|why|when|where|which|who|its|their|(?:the\s+)?(?:time|space)\s+complexity|advantages|disadvantages|benefits|features|limitations|requirements|eligibility|examples|steps|uses|purpose|cost|duration)\b)",source,flags=re.I)
    raw=[x.strip(" ?;.") for x in raw if x.strip(" ?;.")]
    if len(raw)>4:raw=raw[:3]+[" and ".join(raw[3:])]
    if len(raw)<2:return [source]
    subject=PREFIX.sub("",raw[0]).strip()
    if subject==raw[0] or not 1<=len(words(subject))<=8:subject=""
    result=[raw[0]]
    for part in raw[1:4]:
        if subject and re.match(r"^(its|their)\b",part,re.I):
            part=re.sub(r"^(its|their)\s+",subject+" ",part,flags=re.I)
        elif subject and re.match(r"^(?:the\s+)?(?:time|space)\s+complexity|^(?:advantages|disadvantages|benefits|features|limitations|requirements|eligibility|examples|steps|uses|purpose|cost|duration)\b",part,re.I):
            part=subject+" "+part
        elif subject and re.search(r"\b(?:it|they)\b",part,re.I):
            part=re.sub(r"\b(?:it|they)\b",subject,part,flags=re.I)
        result.append(part)
    return result[:4]

def retrieve_answer(db_path,question,*,groups,limit=5,department=None,file_type=None,document_id=None,autocorrect=True):
    """Retrieve each clear subquestion independently with the same authorized scope."""
    scope=dict(groups=groups,department=department,file_type=file_type,document_id=document_id,autocorrect=autocorrect)
    facets=decompose(question)
    whole=search(db_path,question,limit=limit,contextual=bool(BROAD.search(question)),**scope)
    # When an apparently broad definition of two entities has no whole-query
    # support, try each noun phrase instead of pretending the compound is covered.
    if len(facets)==1 and not whole.get("evidence"):
        nouns=re.match(r"^(what (?:is|are)|define|describe|explain) (.+?) and (.+?)[? ]*$",question.strip(),re.I)
        if nouns and all(1<=len(words(nouns[i]))<=6 for i in (2,3)):
            facets=[nouns[1]+" "+nouns[2],nouns[1]+" "+nouns[3]]
    results=[whole] if len(facets)==1 else [
        search(db_path,part,limit=limit,contextual=bool(BROAD.search(part)),**scope) for part in facets
    ]
    # Allocate coverage round-robin before filling remaining slots.
    selected=[];seen=set()
    max_items=min(10,max(1,limit))
    def take(item):
        key=evidence_key(item)
        if key not in seen and len(selected)<max_items:
            seen.add(key);selected.append(item)
    if len(results)>1:
        for result in results:
            if result.get("evidence"):take(result["evidence"][0])
        for result in results:
            for item in result.get("evidence",[]):take(item)
        for item in whole.get("evidence",[]):take(item)
    else:
        for item in whole.get("evidence",[]):take(item)
    # Add only locally adjacent source context anchored to a directly matched passage,
    # and only for explanatory questions. Directly matched evidence stays first.
    for result in results:
        direct={evidence_key(x) for x in result.get("evidence",[])}
        if direct & seen:
            for item in result.get("context_evidence",[]):
                if tuple(item.get("anchor_key",())) in seen:
                    take(item)
    coverage=[]
    for part,result in zip(facets,results):
        coverage.append({"question":part,"keys":[evidence_key(x) for x in result.get("evidence",[])]})
    related=[];seen_related=set();suggestions=[];seen_q=set()
    for result in results+[whole]:
        for item in result.get("related_evidence",[]):
            key=evidence_key(item)
            if key not in seen and key not in seen_related and len(related)<3:
                seen_related.add(key);related.append(item)
        for item in result.get("suggestions",[]):
            if item["question"] not in seen_q and len(suggestions)<3:
                seen_q.add(item["question"]);suggestions.append(item)
    # Correct the full question only when it was corrected as a whole.
    result={k:v for k,v in whole.items() if k not in {"evidence","suggestions","related_evidence","context_evidence","corrected_question"}}
    if len(facets)==1 and whole.get("corrected_question"):
        result["corrected_question"]=whole["corrected_question"]
    result.update(evidence=selected,related_evidence=related,suggestions=suggestions,
                  semantic_active=any(x.get("semantic_active",False) for x in results+[whole]),
                  facet_coverage=coverage,status="matched" if any(x.get("evidence_type")!="adjacent_context" for x in selected) else "insufficient_evidence")
    if result["semantic_active"]:result["retrieval"]="qdrant_semantic_sparse_plus_bm25"
    if selected:result["message"]="Answer assembled from the cited source passages."
    return result

def normalize_text(text):
    return " ".join(text.strip().split())

def row_sentence(text):
    if ";" not in text:return None
    fields=[]
    for pair in text.split(";"):
        if ":" not in pair:return None
        name,value=(x.strip() for x in pair.split(":",1))
        if not name or not value or len(name)>70:return None
        fields.append((name,value))
    if len(fields)<2 or fields[0][0].casefold() not in ROW_KEY:return None
    facts=[f"the {key.casefold()} is {value}" for key,value in fields[1:]]
    joined=facts[0] if len(facts)==1 else ", ".join(facts[:-1])+" and "+facts[-1]
    return f"For {fields[0][1]}, {joined}."

def source_clause(text,locator):
    # Table rows are deterministic field/value extractions, not contiguous quotes.
    if re.search(r"(?:table \d+.*row|CSV row|sheet .*row)",locator,re.I):
        row=row_sentence(text)
        if row:return row
    lines=[x.strip() for x in text.splitlines() if x.strip()]
    if len(lines)==2 and not END.search(lines[0]):
        return lines[0].rstrip(":")+" — "+normalize_text(lines[1])
    if len(lines)==2 and lines[0].endswith("?"):
        return normalize_text(lines[1])
    return normalize_text(text)

def sentence_end(text):
    if not text:return text
    return text if END.search(text) else text+"."

def _simple(text):
    # Only fuse ordinary declarative clauses that repeat the identical subject.
    # Avoid splitting headings, equations, multi-sentence passages or questions.
    if len(text)>500 or re.search(r"[?!;\n]",text):return None
    body=text[:-1] if text.endswith(".") else text
    if re.search(r"\.\s+[A-Z]",body):return None
    match=CLAUSE.match(body)
    if not match or not match[3].strip():return None
    return match[1],match[2]+match[3]

def _relation(simple):
    if not simple:return None
    m=re.match(r"^The (time complexity|space complexity|purpose|duration|cost|role|function) of (.+)$",simple[0],re.I)
    return (m[2].casefold(),m[1].casefold()) if m else None

def ordered_facts(facts):
    # Group repeated named subjects before their explicit properties. Preserve
    # original anchor/neighbor ordering whenever pronoun context is present.
    if any(f["item"].get("evidence_type")=="adjacent_context" for f in facts):return facts
    direct_subjects={simple[0].casefold() for f in facts if (simple:=_simple(f["text"])) and not _relation(simple)}
    groups={};keys=[]
    for i,f in enumerate(facts):
        simple=_simple(f["text"]);relation=_relation(simple)
        key=(relation[0] if relation and relation[0] in direct_subjects else simple[0].casefold() if simple and not relation else f"#{i}")
        if key not in groups:keys.append(key);groups[key]=[]
        groups[key].append(f)
    return [f for key in keys for f in sorted(groups[key],key=lambda x:bool(_relation(_simple(x["text"]))))]

def _conflicting_values(question,evidence):
    if not NUMERIC_QUESTION.search(question):return False
    doc_values={}
    for item in evidence:
        if item.get("evidence_type")=="adjacent_context":continue
        units=doc_values.setdefault(item["document_id"],{})
        for number,unit in NUMERIC_VALUE.findall(item["text"]):
            unit=unit.casefold().rstrip("s")
            units.setdefault(unit,set()).add(number.replace(",",""))
    docs=list(doc_values.values())
    for i,left in enumerate(docs):
        for right in docs[i+1:]:
            if any(left[k]!=right[k] for k in left.keys()&right.keys()):return True
    return False

def compose_answer(question,evidence,coverage=None):
    """Combine exact supported clauses and table fields with traceable references.

    This is deliberately constrained, not arbitrary paraphrasing. Each segment
    carries one or more 1-based evidence references, so the UI/TTS can render a
    continuous answer while preserving source auditability.
    """
    evidence=list(evidence)
    if not evidence:return None
    confirmed={evidence_key(i) for i in evidence if i.get("evidence_type")!="adjacent_context"}
    if not confirmed:return None
    coverage=coverage or [{"question":question,"keys":list(confirmed)}]
    missing=[x["question"] for x in coverage if not any(tuple(k) in confirmed for k in x["keys"])]
    partial=bool(missing)
    conflict=_conflicting_values(question,evidence)
    # Build proposed facts, collapsing exact duplicate wording while retaining all references.
    facts=[];lookup={}
    # Keep adjacent context directly after its own source anchor, never after
    # an unrelated passage where a pronoun could change referent.
    indexed=list(enumerate(evidence,1));ordered=[];used=set()
    for index,item in indexed:
        if item.get("evidence_type")=="adjacent_context":continue
        ordered.append((index,item));used.add(index)
        for ci,context in indexed:
            if ci not in used and tuple(context.get("anchor_key",()))==evidence_key(item):
                ordered.append((ci,context));used.add(ci)
    for index,item in ordered:
        text=source_clause(item["text"],item["locator"]).strip()
        if not text:continue
        key=normalize_text(text).casefold().rstrip(".")
        if key in lookup:
            facts[lookup[key]]["citations"].append(index);continue
        lookup[key]=len(facts)
        facts.append({"text":sentence_end(text),"citations":[index],"item":item})
    if not facts:return None
    paragraphs=[]
    if conflict:
        # Never silently combine conflicting numeric values across policies.
        for fact in facts:
            ref=fact["item"];text=f"{ref['title']} states: "+fact["text"]
            paragraphs.append([{"text":text,"citations":fact["citations"]}])
    else:
        segment_list=[];previous_subject=None;previous_plain=False
        for fact in ordered_facts(facts):
            text=fact["text"];simple=_simple(text);relation=_relation(simple)
            if relation and previous_subject==relation[0] and not relation[0].endswith("s") and segment_list:
                segment_list.append({"text":" Its "+relation[1]+" "+simple[1]+".","citations":fact["citations"]})
                previous_subject=relation[0];previous_plain=False;continue
            if simple and previous_plain and not relation and previous_subject==simple[0].casefold() and segment_list:
                # Same subject, distinct exact predicates: remove the repeated
                # subject and join using a neutral coordination conjunction.
                segment_list[-1]["text"]=segment_list[-1]["text"].rstrip(".")
                segment_list.append({"text":" and "+simple[1]+".","citations":fact["citations"]})
            else:
                if segment_list and len("".join(x["text"] for x in segment_list))+len(text)>900:
                    paragraphs.append(segment_list);segment_list=[];previous_subject=None;previous_plain=False
                segment_list.append({"text":(" " if segment_list else "")+text,"citations":fact["citations"]})
            previous_subject=simple[0].casefold() if simple else None
            previous_plain=bool(simple and not relation)
        if segment_list:paragraphs.append(segment_list)
    return {"mode":"composed_from_sources","paragraphs":paragraphs,"partial":partial,"unanswered_parts":missing,
            "multiple_values":conflict,"notice":"Assembled from cited source facts; not a generative or independently verified answer."}
