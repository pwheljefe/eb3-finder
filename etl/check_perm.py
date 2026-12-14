#!/usr/bin/env python3
"""Check dol.gov for a newer PERM disclosure file; if found, download it and rebuild eb3.json/prof.json."""
import datetime as D, json, re, subprocess, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = "https://www.dol.gov/media/PERM_Disclosure_Data_FY{fy}_Q{q}.xlsx"
UA = {"User-Agent": "Mozilla/5.0 (eb3-finder; github.com/pwheljefe/eb3-finder)"}


def exists(url):
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers=dict(UA, Range="bytes=0-0") if method == "GET" else UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status in (200, 206)
        except Exception:  # noqa: BLE001
            continue
    return False


def main():
    cur = json.loads((ROOT / "eb3.json").read_text()).get("meta", {}).get("label", "FY2026 Q4")
    m = re.match(r"FY(\d{4}) Q(\d)", cur)
    have = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    today = D.date.today()
    fy = today.year + (1 if today.month >= 10 else 0)
    cands = [(f, q) for f in (fy, fy - 1) for q in (4, 3, 2, 1) if (f, q) > have]
    for f, q in sorted(cands, reverse=True):
        url = URL.format(fy=f, q=q)
        if exists(url):
            print("new PERM file:", url)
            dest = ROOT / "perm.xlsx"
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=900) as r, open(dest, "wb") as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
            subprocess.run([sys.executable, str(ROOT / "etl" / "build_perm.py"), str(dest), f"FY{f} Q{q}"], check=True)
            dest.unlink()
            return
    print("no newer PERM file than", cur)


if __name__ == "__main__":
    main()
