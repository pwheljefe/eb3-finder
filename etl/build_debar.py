#!/usr/bin/env python3
"""Download DOL OFLC program debarment list (PDF: PERM, H-2A, H-2B) and write debarred.json (active debarments)."""
import datetime as D, io, json, re, sys, urllib.request
from pathlib import Path
import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
URL = "https://www.dol.gov/agencies/eta/foreign-labor/program-debarments"
SUF = re.compile(r"\b(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LP|LLP|PLLC|PC|DBA)\b")
DATE = re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}")


def key(n):
    n = re.sub(r"[^A-Z0-9 ]", " ", str(n).upper())
    return re.sub(r"\s+", " ", SUF.sub(" ", n)).strip()


def pdate(s):
    s = re.sub(r"\s+", " ", s).replace(" ,", ",")
    for f in ("%B %d, %Y", "%B %d %Y"):
        try:
            return D.datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def program(text, cur):
    t = (text or "").upper()
    hits = [(t.rfind("PERMANENT LABOR CERTIFICATION"), "PERM"), (t.rfind("H-2A"), "H-2A"), (t.rfind("H-2B"), "H-2B")]
    pos, prog = max(hits)
    return prog if pos >= 0 else cur


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (eb3-finder; github.com/pwheljefe/eb3-finder)"})
    data = urllib.request.urlopen(req, timeout=120).read()
    today = D.date.today()
    out, cur = [], "?"
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            tables = page.find_tables()
            top = 0
            for tb in tables:
                above = page.crop((0, top, page.width, max(top + 1, tb.bbox[1]))).extract_text() or ""
                cur = program(above, cur)
                top = tb.bbox[3]
                for row in tb.extract():
                    cells = [re.sub(r"\s+", " ", c or "").strip() for c in row]
                    if not cells or not cells[0] or re.match(r"(entity|employer name|name)\b", cells[0], re.I):
                        continue
                    dates = [pdate(m.group(0)) for c in cells for m in DATE.finditer(c)]
                    dates = [d for d in dates if d]
                    if not dates:
                        continue
                    end = dates[1] if len(dates) > 1 else None
                    if end and end < today:
                        continue
                    name = re.sub(r"\*+", "", cells[0]).strip()
                    loc = next((c for c in cells[1:] if re.search(r",\s*[A-Z][a-z]", c) and not DATE.search(c)), "")
                    out.append({"name": name, "key": key(name), "loc": loc, "end": end.isoformat() if end else None, "program": cur})
            rest = page.crop((0, top, page.width, page.height)).extract_text() if top < page.height else ""
            cur = program(rest, cur)
    if not out:
        sys.exit("no debarment rows parsed")
    (ROOT / "debarred.json").write_text(json.dumps({"source": URL, "built": today.isoformat(), "items": out}, ensure_ascii=False, separators=(",", ":")))
    import collections
    print(len(out), "active debarments", dict(collections.Counter(x["program"] for x in out)), out[:3])


if __name__ == "__main__":
    main()
