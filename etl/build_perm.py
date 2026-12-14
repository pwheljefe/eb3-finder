#!/usr/bin/env python3
"""Build eb3.json + prof.json from a DOL PERM disclosure file (new ETA-9089 format, FY2025+).

Usage: python etl/build_perm.py PERM_Disclosure_Data_FY2026_Q4.xlsx "FY2026 Q4"
Writes eb3.json and prof.json in the repo root.
"""
import collections as C, datetime as D, json, math, re, statistics, sys
from pathlib import Path
from python_calamine import CalamineWorkbook

ROOT = Path(__file__).resolve().parent.parent
ETL = ROOT / "etl"
SOCMAP = json.loads((ETL / "socmap.json").read_text())          # SOC6 -> 0 unskilled / 1 skilled (from FY2024)
HIST = json.loads((ETL / "hist.json").read_text())              # group -> year -> employer keys certified
BASE = D.date(2020, 1, 1)
STAT = {"Certified": 0, "Certified - Expired": 1, "Denied": 2, "Withdrawn": 3}
SUF = re.compile(r"\b(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LP|LLP|PLLC|PC|DBA)\b")
FREE = re.compile(r"(gmail|yahoo|hotmail|outlook|aol|icloud|live|msn|comcast|sbcglobal|att|verizon|mail|me|naver|daum|qq|protonmail|ymail)\.")
STN = {'ALABAMA':'AL','ALASKA':'AK','ARIZONA':'AZ','ARKANSAS':'AR','CALIFORNIA':'CA','COLORADO':'CO','CONNECTICUT':'CT','DELAWARE':'DE','DISTRICT OF COLUMBIA':'DC','FLORIDA':'FL','GEORGIA':'GA','HAWAII':'HI','IDAHO':'ID','ILLINOIS':'IL','INDIANA':'IN','IOWA':'IA','KANSAS':'KS','KENTUCKY':'KY','LOUISIANA':'LA','MAINE':'ME','MARYLAND':'MD','MASSACHUSETTS':'MA','MICHIGAN':'MI','MINNESOTA':'MN','MISSISSIPPI':'MS','MISSOURI':'MO','MONTANA':'MT','NEBRASKA':'NE','NEVADA':'NV','NEW HAMPSHIRE':'NH','NEW JERSEY':'NJ','NEW MEXICO':'NM','NEW YORK':'NY','NORTH CAROLINA':'NC','NORTH DAKOTA':'ND','OHIO':'OH','OKLAHOMA':'OK','OREGON':'OR','PENNSYLVANIA':'PA','RHODE ISLAND':'RI','SOUTH CAROLINA':'SC','SOUTH DAKOTA':'SD','TENNESSEE':'TN','TEXAS':'TX','UTAH':'UT','VERMONT':'VT','VIRGINIA':'VA','WASHINGTON':'WA','WEST VIRGINIA':'WV','WISCONSIN':'WI','WYOMING':'WY','PUERTO RICO':'PR','GUAM':'GU','VIRGIN ISLANDS':'VI','NORTHERN MARIANA ISLANDS':'MP','AMERICAN SAMOA':'AS'}


def key(n):
    n = re.sub(r"[^A-Z0-9 ]", " ", str(n).upper())
    return re.sub(r"\s+", " ", SUF.sub(" ", n)).strip()


def norm(t):
    return re.sub(r"\s+", " ", str(t or "").strip()).upper()


def stn(t):
    t = norm(t)
    return STN.get(t, t)


def num(v):
    try:
        return float(str(v).replace("$", "").replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def yearly(w, p):
    w, p = num(w), str(p).lower()
    if not w:
        return 0
    if w >= 10000:
        return w
    if "hour" in p:
        return w * 2080
    if "bi" in p:
        return w * 26
    if "week" in p:
        return w * 52
    if "month" in p:
        return w * 12
    return w * 2080 if w < 200 else w


def dt(v):
    if isinstance(v, D.datetime):
        return v.date()
    if isinstance(v, D.date):
        return v
    try:
        return D.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def txt(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    v = str(v or "").strip()
    return "" if v.lower() == "nan" else v


def main(path, label):
    rows = CalamineWorkbook.from_path(path).get_sheet_by_index(0).to_python()
    H = rows[0]
    ix = {h: i for i, h in enumerate(H)}
    g = lambda r, k: r[ix[k]] if k in ix else ""
    recs = []
    for r in rows[1:]:
        o = g(r, "OCCUPATION_TYPE")
        w = yearly(g(r, "JOB_OPP_WAGE_FROM"), g(r, "JOB_OPP_WAGE_PER"))
        soc = str(g(r, "PWD_SOC_CODE")).strip()[:7]
        if o == "Non-professional":
            c = SOCMAP.get(soc, 1)
            if c == 0 and w >= 60000:
                c = 1
        elif o in ("Professional occupation", "College/University Teacher"):
            c = 2
        else:
            c = 1
        recs.append(dict(
            emp=g(r, "EMP_BUSINESS_NAME"), phone=g(r, "EMP_PHONE"), email=g(r, "EMP_POC_EMAIL"),
            naics=g(r, "EMP_NAICS"), size=g(r, "EMP_NUM_PAYROLL"),
            title=g(r, "JOB_TITLE"), city=g(r, "PRIMARY_WORKSITE_CITY") or g(r, "EMP_CITY"),
            st=g(r, "PRIMARY_WORKSITE_STATE") or g(r, "EMP_STATE"), c=c, s=STAT.get(g(r, "CASE_STATUS"), 3),
            w=w, d=dt(g(r, "DECISION_DATE")), rcv=dt(g(r, "RECEIVED_DATE")),
            soc=soc, soct=str(g(r, "PWD_SOC_TITLE")).strip()))
    # employers
    E, names = {}, C.defaultdict(C.Counter)
    for x in recs:
        k = key(x["emp"]) or "(FARA NUME)"
        x["k"] = k
        names[k][str(x["emp"]).strip()] += 1
        e = E.setdefault(k, {"phone": "", "email": "", "naics": "", "size": ""})
        for f in ("phone", "email", "naics", "size"):
            v = txt(x[f])
            if f == "phone" and re.fullmatch(r"1?\d{10}", v):
                v = re.sub(r"^1?(\d{3})(\d{3})(\d{4})$", r"(\1) \2-\3", v)
            if v:
                e[f] = v
    ek = sorted(E)
    ei = {k: i for i, k in enumerate(ek)}
    emps = [[names[k].most_common(1)[0][0], E[k]["phone"], E[k]["email"], E[k]["naics"], E[k]["size"]] for k in ek]

    def stats(grp):
        agg = C.defaultdict(lambda: {"c": 0, "dn": 0, "days": []})
        for x in recs:
            if (x["c"] == 2) != (grp == 1):
                continue
            a = agg[x["k"]]
            if x["s"] < 2:
                a["c"] += 1
                if x["rcv"] and x["d"]:
                    a["days"].append((x["d"] - x["rcv"]).days)
            elif x["s"] == 2:
                a["dn"] += 1
        hs = {y: set(v) for y, v in HIST[str(grp)].items()}
        out = {}
        for k, a in agg.items():
            ny = sum(1 for y in ("24", "25") if k in hs.get(y, ())) + (1 if a["c"] else 0)
            mask = (1 if k in hs.get("24", ()) else 0) | (2 if k in hs.get("25", ()) else 0) | (4 if a["c"] else 0)
            tot = a["c"] + a["dn"]
            rate = a["c"] / tot if tot else 0
            med = round(statistics.median(a["days"])) if a["days"] else 0
            sc = [0, 10, 25, 40][ny] + rate * 30 + min(30, 10 * math.log10(a["c"] + 1))
            out[k] = [mask, round(rate * 100), med, round(sc)]
        return out

    ST = {0: stats(0), 1: stats(1)}
    cnt = C.Counter(e[2].lower() for e in emps if e[2])

    def cls(e, staff):
        em = e[2].lower()
        loc, _, dom = em.partition("@")
        try:
            size = int(float(str(e[4]).replace(",", "") or 0))
        except ValueError:
            size = 0
        if cnt[em] >= 3 or re.search(r"law|legal|esq|attorney|visa|perm|immigra", dom):
            return 1
        if staff or "jobandtalent" in dom:
            return 2
        if re.search(r"immig|perm|visa|greencard|gcteam|mobility|i-?9|hrimm|compliance|labor\.?cert", loc):
            return 0
        if size >= 500:
            return 3
        return 4

    G, T, L, S, K, KT = {}, {}, {}, {}, {}, {}
    idx = lambda d, v: d.setdefault(v, len(d))
    for x in recs:
        KT[x["soc"]] = x["soct"]
        kk = (ei[x["k"]], idx(T, norm(x["title"])), idx(L, norm(x["city"])), idx(S, stn(x["st"])), x["c"], x["s"], idx(K, x["soc"]))
        a = G.setdefault(kk, [0, 0, 0, 0])
        a[0] += 1
        if x["w"]:
            a[1] += x["w"]
            a[2] += 1
        if x["d"]:
            a[3] = max(a[3], (x["d"] - BASE).days)
    rows = [list(k[:6]) + [a[0], round(a[1] / a[2]) if a[2] else 0, a[3], k[6]] for k, a in G.items()]
    Tl, Ll, Sl = list(T), list(L), list(S)
    dates = [x["d"] for x in recs if x["d"]]
    meta = {"label": label, "from": min(dates).isoformat(), "to": max(dates).isoformat(), "cases": len(recs),
            "built": D.datetime.now(D.timezone.utc).isoformat(timespec="seconds")}

    def pack(pred, fn):
        rr = [r for r in rows if pred(r[4])]
        ue, ut, ul, us = (sorted({r[i] for r in rr}) for i in range(4))
        me, mt, ml, ms = ({v: i for i, v in enumerate(u)} for u in (ue, ut, ul, us))
        grp = 1 if fn == "prof.json" else 0
        E2 = []
        for i in ue:
            e = emps[i]
            staff = 1 if str(e[3]).startswith("5613") else 0
            E2.append(e + [staff] + ST[grp].get(ek[i], [4, 0, 0, 0]) + [cls(e, staff)])
        o = {"src": "DOL PERM Disclosure " + label, "meta": meta, "E": E2, "T": [Tl[i] for i in ut], "L": [Ll[i] for i in ul],
             "S": [Sl[i] for i in us], "K": [[k, KT[k]] for k in K], "R": [[me[r[0]], mt[r[1]], ml[r[2]], ms[r[3]]] + r[4:] for r in rr]}
        (ROOT / fn).write_text(json.dumps(o, separators=(",", ":"), ensure_ascii=False))
        print(fn, len(rr), "groups", sum(r[6] for r in rr), "cases", len(ue), "employers")

    pack(lambda c: c in (0, 1), "eb3.json")
    pack(lambda c: c == 2, "prof.json")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
