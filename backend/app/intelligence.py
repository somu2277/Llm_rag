"""Bounded, deterministic PDF table extraction and extractive document analysis."""
from collections import Counter
import io,re

WORD=re.compile(r"[^\W_]+",re.UNICODE)
IGNORED=set("a an the is are of to in with and or by for from on at this that it as be was were will have has can may should must".split())

def pdf_tables(raw,max_pages=500,max_rows=1200,max_tables=50,max_chars=1_500_000):
    """Extract ruled tables with original row coordinates; no invented cells."""
    import pdfplumber
    results=[];row_count=0;char_count=0;truncated=False;warnings=[]
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for page_no,page in enumerate(pdf.pages[:max_pages],1):
            try:
                if page.width*page.height>25_000_000 or len(page.edges)>4000:
                    warnings.append(f"Page {page_no} skipped for table complexity limits.");continue
                tables=page.extract_tables()
                for table_no,rows in enumerate(tables,1):
                    if len(results)>=max_tables or row_count>=max_rows:
                        truncated=True;break
                    clean=[]
                    for ordinal,row in enumerate(rows,1):
                        cells=[" ".join(str(x).split())[:1500] if x is not None else "" for x in row[:40]]
                        if any(cells):clean.append((ordinal,cells))
                    if len(clean)<2 or max(len(r[1]) for r in clean)<2:continue
                    width=max(len(r[1]) for r in clean)
                    if width>40:continue
                    first=clean[0][1]
                    # Do not guess a header if initial values are numeric or repeated.
                    header_used=(len(first)==width and all(x and re.search(r"[A-Za-z]",x) and not re.match(r"^[\d$₹€£]",x) for x in first) and len(set(first))==width)
                    headers=first if header_used else [f"Column {i+1}" for i in range(width)]
                    data=clean[1:] if header_used else clean
                    if not data:continue
                    output=[]
                    for ordinal,cells in data:
                        size=sum(len(x) for x in cells)
                        if row_count>=max_rows or char_count+size>max_chars:truncated=True;break
                        char_count+=size
                        output.append({"row":ordinal,"cells":cells+[""]*(width-len(cells))})
                        row_count+=1
                    if output:results.append({"page":page_no,"table":table_no,"headers":headers,"header_from_pdf":header_used,"rows":output})
                if truncated:break
            except Exception:
                warnings.append(f"Page {page_no} table layout could not be extracted.")
            finally:page.close()
    if truncated:warnings.append("Table extraction reached its row/table/text limit.")
    return {"tables":results,"warnings":warnings,"truncated":truncated}

def indexed_table_segments(table_result):
    for table in table_result["tables"]:
        for row in table["rows"]:
            values=[f"{header}: {value}" for header,value in zip(table["headers"],row["cells"]) if value]
            if values:
                yield ("; ".join(values),f"Page {table['page']}, Table {table['table']}, Row {row['row']}")

def extractive_overview(rows,limit=5):
    """Rank source passages by corpus term salience; keep all returned words verbatim."""
    from .assist import passages
    candidates=[];seen=set()
    for row in rows:
        for passage in passages(row["text"]):
            text=passage.strip()
            if not 20<=len(text)<=1200 or text in seen:continue
            tokens=[w.casefold() for w in WORD.findall(text) if len(w)>2 and w.casefold() not in IGNORED]
            if not tokens:continue
            seen.add(text);candidates.append((row["locator"],text,tokens))
            if len(candidates)>=300:break
        if len(candidates)>=300:break
    counts=Counter(w for _,_,words in candidates for w in set(words))
    def salience(i):
        loc,text,words=candidates[i]
        return sum(counts[w] for w in set(words))/(len(words)**.65)+1/(1+i)
    ranked=sorted(range(len(candidates)),key=lambda i:(-salience(i),i))
    chosen=[];locations=set()
    for i in ranked:
        loc,text,words=candidates[i]
        # Prefer broad coverage, rather than five excerpts from the first page.
        if loc in locations and i not in ranked[:2]:continue
        chosen.append(i);locations.add(loc)
        if len(chosen)>=limit:break
    return [{"text":candidates[i][1],"locator":candidates[i][0]} for i in sorted(chosen)]
