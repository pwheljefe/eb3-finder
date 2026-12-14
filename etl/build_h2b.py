#!/usr/bin/env python3
"""Update h2b.json from the official SeasonalJobs.dol.gov daily H-2B feed.

The feed holds H-2B applications with a Notice of Acceptance from the previous 20 days.
New jobs are merged into h2b.json (kept until their end date), each with the date we first saw it.
Source: https://seasonaljobs.dol.gov/feeds
"""
import datetime as D, io, json, re, sys, urllib.request, zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "h2b.json"
URL = "https://api.seasonaljobs.dol.gov/datahub-search/sjCaseData/zip/h2b/{date}"


def fetch(date):
    req = urllib.request.Request(URL.format(date=date), headers={"User-Agent": "eb3-finder (github.com/pwheljefe/eb3-finder)"})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".json"))
        return json.loads(z.read(name))


def clean(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = re.sub(r"\s+", " ", v).strip()
        if v.upper() in ("", "N/A", "NA", "NONE", "NULL"):
            return None
    return v


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def iso(d):
    if not d:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return D.datetime.strptime(str(d)[:11], fmt).date().isoformat()
        except ValueError:
            pass
    return str(d)[:10] if re.match(r"\d{4}-\d{2}-\d{2}", str(d)) else None


def short(t, n):
    t = clean(t) or ""
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def job(r, today):
    return {
        "id": r.get("caseNumber"),
        "title": short(r.get("tempneedJobtitle") or r.get("jobTitle"), 120),
        "occ": clean(r.get("tempneedSocTitle") or r.get("socTitle")),
        "soc": clean(r.get("tempneedSoc") or r.get("socCode")),
        "employer": clean(r.get("empTradeName")) or clean(r.get("empBusinessName")),
        "city": clean(r.get("jobCity")),
        "state": clean(r.get("jobState")),
        "workers": int(num(r.get("tempneedWkrPos")) or 0),
        "start": iso(r.get("tempneedStart")),
        "end": iso(r.get("tempneedEnd")),
        "hours": num(r.get("jobHoursTotal")),
        "wage": num(r.get("wageFrom")),
        "wageTo": num(r.get("wageTo")),
        "per": clean(r.get("wagePer")),
        "exp": int(num(r.get("jobMinexpmonths")) or 0),
        "edu": clean(r.get("jobMinedu")),
        "housing": str(r.get("recIsLodging")).strip().upper() in ("TRUE", "1", "Y", "YES"),
        "housingRaw": clean(str(r.get("recIsLodging"))) if r.get("recIsLodging") is not None else None,
        "accepted": (clean(r.get("dateAcceptanceLtrIssued")) or "")[:10] or None,
        "email": clean(r.get("recApplyEmail")),
        "phone": clean(r.get("recApplyPhone")),
        "url": clean(r.get("recApplyUrl")),
        "duties": short(r.get("jobDuties"), 500),
        "seen": min(today, (clean(r.get("dateAcceptanceLtrIssued")) or today)[:10]),
    }


def main():
    today = D.datetime.now(ZoneInfo("America/New_York")).date()
    feed, feed_date = None, None
    for i in range(5):
        d = (today - D.timedelta(days=i)).isoformat()
        try:
            feed, feed_date = fetch(d), d
            break
        except Exception as e:  # noqa: BLE001
            print(f"feed {d} unavailable: {e}", file=sys.stderr)
    if feed is None:
        sys.exit("no H-2B feed available")
    unwrap = lambda f: next((v for v in f.values() if isinstance(v, list)), []) if isinstance(f, dict) else f
    feed = unwrap(feed)
    if not OUT.exists():  # first run: also pull older daily files (each covers 20 days) to start with more jobs
        for back in range(15, 181, 15):
            d = (today - D.timedelta(days=back)).isoformat()
            try:
                feed += unwrap(fetch(d))
            except Exception as e:  # noqa: BLE001
                print(f"backfill {d} unavailable: {e}", file=sys.stderr)
    if feed and not any(k in feed[0] for k in ("tempneedJobtitle", "jobTitle")):
        print("unexpected keys:", sorted(feed[0])[:60], file=sys.stderr)

    old = {}
    old_existed = OUT.exists()
    if OUT.exists():
        old = {j["id"]: j for j in json.loads(OUT.read_text()).get("jobs", []) if j.get("id")}
    t = today.isoformat()
    new = 0
    new_ids = []
    for r in feed:
        j = job(r, t)
        if not j["id"]:
            continue
        if j["id"] in old:
            j["seen"] = min(old[j["id"]].get("seen", t), j["seen"])
        else:
            new += 1
            new_ids.append(j["id"])
        old[j["id"]] = j
    jobs = [j for j in old.values() if (j.get("end") or "9999") >= t]
    jobs.sort(key=lambda j: (j.get("seen") or "", j.get("accepted") or ""), reverse=True)
    meta = {"feedDate": feed_date, "built": D.datetime.now(D.timezone.utc).isoformat(timespec="seconds"),
            "source": "https://seasonaljobs.dol.gov/feeds", "count": len(jobs), "newToday": sum(1 for j in jobs if j.get("seen") == t), "added": new,
            "workers": sum(j.get("workers") or 0 for j in jobs)}
    (ROOT / "etl" / ".new_ids.json").write_text(json.dumps(new_ids if old_existed else []))
    OUT.write_text(json.dumps({"meta": meta, "jobs": jobs}, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
