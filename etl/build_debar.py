#!/usr/bin/env python3
"""Download DOL OFLC program debarment lists (PERM, H-2A, H-2B) and write debarred.json (active debarments)."""
import datetime as D, json, re, sys, urllib.request
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
URL = "https://www.dol.gov/agencies/eta/foreign-labor/program-debarments"
SUF = re.compile(r"\b(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LP|LLP|PLLC|PC|DBA)\b")


def key(n):
    n = re.sub(r"[^A-Z0-9 ]", " ", str(n).upper())
    return re.sub(r"\s+", " ", SUF.sub(" ", n)).strip()


def date(s):
    s = re.sub(r"\s+", " ", s or "").strip()
    for f in ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y", "%B %d %Y"):
        try:
            return D.datetime.strptime(s, f).date()
        except ValueError:
            pass
    m = re.search(r"([A-Z][a-z]+ \d{1,2}, \d{4})", s)
    return date(m.group(1)) if m and m.group(1) != s else None


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (eb3-finder; github.com/pwheljefe/eb3-finder)"})
    html = urllib.request.urlopen(req, timeout=120).read().decode("utf-8", "replace")
    soup = BeautifulSoup(html, "html.parser")
    today = D.date.today()
    out = []
    for t in soup.find_all("table"):
        prev = t.find_previous(["h2", "h3", "h4", "strong", "p"])
        ctx = " ".join(x.get_text(" ", strip=True) for x in t.find_all_previous(["h2", "h3", "h4"], limit=2)).upper()
        prog = "PERM" if "PERMANENT" in ctx else "H-2A" if "H-2A" in ctx else "H-2B" if "H-2B" in ctx else "?"
        rows = t.find_all("tr")
        if not rows:
            continue
        head = [c.get_text(" ", strip=True).lower() for c in rows[0].find_all(["th", "td"])]
        ie = next((i for i, h in enumerate(head) if "end" in h), None)
        il = next((i for i, h in enumerate(head) if "location" in h or "city" in h), None)
        for r in rows[1:]:
            c = [x.get_text(" ", strip=True) for x in r.find_all(["td", "th"])]
            if not c or not c[0]:
                continue
            end = date(c[ie]) if ie is not None and ie < len(c) else None
            if end and end < today:
                continue
            name = re.sub(r"\*+$", "", c[0]).strip()
            out.append({"name": name, "key": key(name), "loc": c[il] if il is not None and il < len(c) else "",
                        "end": end.isoformat() if end else None, "program": prog})
    if not out:
        txt = soup.get_text(" ", strip=True)
        i = txt.find("Debarment List")
        print("DEBUG len", len(html), "tables", len(soup.find_all("table")), "title", soup.title.string if soup.title else None, file=sys.stderr)
        print("DEBUG text:", txt[max(0, i - 200): i + 1500], file=sys.stderr)
        print("DEBUG links:", [a.get("href") for a in soup.find_all("a") if a.get("href") and ("debar" in a.get("href").lower() or a.get("href").lower().endswith((".pdf", ".xlsx")))][:40], file=sys.stderr)
        sys.exit("no debarment rows parsed")
    (ROOT / "debarred.json").write_text(json.dumps({"source": URL, "built": today.isoformat(), "items": out}, ensure_ascii=False, separators=(",", ":")))
    print(len(out), "active debarments")


if __name__ == "__main__":
    main()
