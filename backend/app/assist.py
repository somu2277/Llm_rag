"""Spelling and question prompts from the current authorized search candidates only."""
import re
from collections import Counter

TOKEN = re.compile(r"[^\W_]+")
# Explicit question-word slips must not turn ordinary content words into stop words.
QUESTION_TYPOS = {"waht":"what", "whta":"what", "wat":"what", "whatt":"what",
                  "hwo":"how", "teh":"the", "whre":"where", "whcih":"which",
                  "explan":"explain", "expalin":"explain"}


def nearby(a, b, budget):
    """Bounded edit distance, including a single adjacent swap as one edit."""
    if abs(len(a)-len(b)) > budget:
        return budget+1
    if a[0] != b[0] and a[-1] != b[-1] and budget == 1:
        return 2
    before, prev = {}, {j:j for j in range(budget+1)}
    high = budget+1
    for i, ch in enumerate(a, 1):
        row = {0:i}
        for j in range(max(1,i-budget), min(len(b),i+budget)+1):
            cost = min(prev.get(j,high)+1, row.get(j-1,high)+1,
                       prev.get(j-1,high)+(ch != b[j-1]))
            if i>1 and j>1 and a[i-2]==b[j-1] and ch==b[j-2]:
                cost = min(cost, before.get(j-2,high)+1)
            row[j] = cost
        if min(row.values()) > budget:
            return high
        before, prev = prev, row
    return prev.get(len(b),high)


def correct(question, rows, concepts, stop):
    # Never use a global dictionary of uploaded documents. It could leak private terms.
    vocabulary = set()
    for row in rows:
        for field in ("title","text"):
            vocabulary.update(w.casefold() for w in TOKEN.findall(row[field]) if len(w)<=32)
    replacements = {}
    targets = list(dict.fromkeys(w.casefold() for w in TOKEN.findall(question)))
    candidates = [w for w in vocabulary-stop if w.isalpha() and len(w)>=4]
    for word in targets[:20]:
        if word in stop or word in vocabulary or not word.isalpha():
            continue
        if word in QUESTION_TYPOS:
            replacements[word] = QUESTION_TYPOS[word]
            continue
        if not 4 <= len(word) <= 30 or any(group & vocabulary for group in concepts(word)):
            continue
        budget = 2 if len(word)>=8 else 1
        best, winner = budget+1, None
        letters = Counter(word)
        for other in candidates:
            if abs(len(other)-len(word)) > budget or (word[0]!=other[0] and word[-1]!=other[-1]):
                continue
            if budget == 2 and sum((letters-Counter(other)).values())>2:
                continue
            distance = nearby(word, other, budget)
            if distance < best:
                best, winner = distance, other
            elif distance == best:
                winner = None
        if winner and (len(word)>4 or len(winner)>4 or letters==Counter(winner)):
            replacements[word] = winner
    def replace(m):
        value = replacements.get(m[0].casefold())
        if not value:
            return m[0]
        return value.capitalize() if m[0].istitle() else value
    return TOKEN.sub(replace, question)


def passages(text):
    """Keep a question or a short section heading with the line that answers it."""
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+",text) if s.strip()]
    for i, part in enumerate(parts):
        heading = part.endswith(("?",":")) or (len(part.split())<=5 and not part.endswith((".","!")))
        if heading and i+1<len(parts) and not parts[i+1].endswith(("?",":")):
            yield part+"\n"+parts[i+1]
        elif not part.endswith(("?",":")):
            yield part


def prompts(text):
    # Only form questions with content words that can be found in this passage.
    line = text.splitlines()[0]
    if line.endswith("?"):
        if len(line)<=130:
            yield line
        return
    quantity = re.search(r"\b\d+\s+(hours?|days?|minutes?|weeks?|credits?)\b",text,re.I)
    if quantity:
        duration = re.search(r"\b(days?|hours?|minutes?|weeks?) of ([a-z-]+(?: [a-z-]+){0,2}?)(?= per | each | every |[.,;]|$)",text,re.I)
        if duration:
            yield f"How many {duration[1]} of {duration[2]}?"
    subject = re.split(r"\s+(?:is|are|means|uses?|requires?|supports?|allows?|includes?|helps?|can|must|has|have|takes?|provides?|works?|stores?|runs?|finds?|returns?)\b|[:–—]|\n",text,1,flags=re.I)[0]
    subject = re.sub(r"^(?:[-•*#]+|\d+[.)])\s*","",subject).strip(" .,:")
    if subject == text.rstrip(". ") or not 1<=len(subject.split())<=6 or len(subject)>64:
        return
    if not subject or not subject[0].isalpha() or re.search(r"[;|!?@]",subject):
        return
    if subject.split()[0].lower() in {"he","it","they","this","these","we","you","that","there","to","for","if","in"}:
        return
    action = re.match(r"\s+(uses|requires|includes|stores|returns|supports|provides|means|finds)\b",line[len(subject):],re.I)
    if subject.istitle() and subject.split()[0] in ("The","A","An"):
        subject = subject[0].lower()+subject[1:]
    elif " " in subject and subject.split()[0].istitle() and subject.split()[1].islower():
        subject = subject[0].lower()+subject[1:]
    if action:
        yield f"What does {subject} {action[1][:-1].lower()}?"
    if re.search(r"\bworks?\b",line,re.I):
        yield f"How does {subject} work?"
    if quantity and quantity[1].lower() not in subject.lower():
        yield f"How many {quantity[1]} for {subject}?"
    if re.search(r"\bare\b",line,re.I) or (subject.lower().endswith("s") and not subject.lower().endswith(("ss","is","us")) and not re.search(r"\bis\b",line,re.I)):
        yield f"What are {subject}?"
    else:
        yield f"What is {subject}?"


def related(rows, groups, concepts, words):
    ranked = {}
    keys = set().union(*groups)
    for row in rows:
        for passage in passages(row["text"]):
            tokens = set(words(passage))
            overlap = sum(bool(g & tokens) for g in groups)
            if not overlap:
                continue
            for prompt in prompts(passage):
                terms = concepts(prompt)
                if not terms or any(not g & tokens for g in terms):
                    continue
                new = sum(not (g & keys) for g in terms)
                shared = len(terms)-new
                if not shared or (not new and len(terms)==len(groups)):
                    continue
                # A generic shared word alone isn't enough to suggest a different subject.
                generic = {"time","type","data","days","hours","year","policy","information","list"}
                if shared == 1 and len(groups)>1 and not ((keys & set(words(prompt))) - generic):
                    continue
                key = frozenset(map(frozenset,terms))
                score = (shared, overlap, bool(new), -len(prompt))
                if key not in ranked or score>ranked[key][0]:
                    ranked[key] = (score, {"question":prompt, "document_id":row["document_id"],
                                           "version":row["version_number"]})
    return [item for _,item in sorted(ranked.values(),key=lambda x:x[0],reverse=True)[:3]]
