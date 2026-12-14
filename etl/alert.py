#!/usr/bin/env python3
"""Build the daily alert (GitHub issue body) for new H-2B jobs that match etl/alert.json."""
import datetime as D, json, os, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://pwheljefe.github.io/eb3-finder/#h2b"


def hourly(j):
    w, p, h = j.get("wage") or 0, (j.get("per") or "").lower(), j.get("hours") or 40
    return w if "hour" in p else w / h if "week" in p else w * 12 / 2080 if "month" in p else w / 2080 if "year" in p else w


def main():
    new_ids = set(json.loads((ROOT / "etl" / ".new_ids.json").read_text())) if (ROOT / "etl" / ".new_ids.json").exists() else set()
    cfg = json.loads((ROOT / "etl" / "alert.json").read_text())
    jobs = json.loads((ROOT / "h2b.json").read_text())["jobs"]
    today = D.date.today()
    match = []
    for j in jobs:
        if j["id"] not in new_ids:
            continue
        if j.get("start") and D.date.fromisoformat(j["start"]) - D.timedelta(days=21) < today:
            continue
        txt = f"{j.get('title') or ''} {j.get('occ') or ''}".lower()
        has = lambda k: re.search(r"\b" + re.escape(k) + r"s?\b", txt)
        if not any(has(k) for k in cfg["include"]) or any(has(k) for k in cfg["exclude"]):
            continue
        if hourly(j) < cfg.get("minHourly", 0):
            continue
        match.append(j)
    out = Path(os.environ.get("ALERT_OUT", ROOT / "etl" / ".alert.md"))
    if not match:
        print(f"{len(new_ids)} new jobs, 0 match")
        out.unlink(missing_ok=True)
        return
    match.sort(key=lambda j: -hourly(j))
    lines = [f"**{len(match)} joburi H-2B noi** care se potrivesc (din {len(new_ids)} noi azi). [Deschide site-ul]({SITE})", "",
             "| Job | Firmă | Loc | $/oră | Perioada | Aplică până | Contact |", "|---|---|---|---|---|---|---|"]
    for j in match[:60]:
        dl = (D.date.fromisoformat(j["start"]) - D.timedelta(days=21)).strftime("%d %b") if j.get("start") else "–"
        contact = " · ".join(x for x in [j.get("email") or "", j.get("phone") or "", f"[apply]({j['url'] if str(j.get('url','')).startswith('http') else 'https://' + str(j.get('url'))})" if j.get("url") else ""] if x)
        lines.append(f"| [{j.get('title')}](https://seasonaljobs.dol.gov/jobs/{j['id']}) | {j.get('employer') or ''} | {(j.get('city') or '').title()}, {j.get('state') or ''} | ${hourly(j):.2f} | {j.get('start')} → {j.get('end')} | {dl} | {contact} |")
    if len(match) > 60:
        lines.append(f"\n…și încă {len(match) - 60} pe site.")
    lines.append("\n_Filtrele se schimbă în `etl/alert.json`. Sursa: SeasonalJobs.dol.gov._")
    out.write_text("\n".join(lines))
    print(f"{len(match)} matches -> {out}")


if __name__ == "__main__":
    main()
