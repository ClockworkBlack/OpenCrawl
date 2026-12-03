"""`opencrawl summary [--since <run start>]`: one Markdown page about a run, for a workflow's job summary or a log.

What the run crawled (by outcome, with the sources that need a person), what subject research added, what the
Internet Archive step read for refused sources, where the daytime backfill stands, what is still blocked, and the
database's size and growth. Read from the state files the run just wrote (progress.json, subject_progress.json,
research_last.json, backfill.json, blocked.json) and the database, so it costs no requests.

Subjects are counted, never named, and blocked hosts are listed only by name: the page is safe for a public log.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def outcome(status: str) -> str:
    """A progress status in a few words, for counting."""
    s = status or "never run"
    if s.startswith("partial"):
        return "partial (resumes next run)"
    if s.startswith("blocked"):
        return "blocked by the site"
    if s.startswith("stopped"):
        return "robots.txt disallows"
    if s.startswith("waiting"):
        return "waiting for the off-peak window"
    if s.startswith("skipped"):
        return "not reached (time)"
    if s.startswith("error"):
        return "error"
    if s == "ok":
        return "ok"
    return s.split(":")[0].split(" (")[0]


def _cell(s: str, n: int = 160) -> str:
    return re.sub(r"[|`\r\n]", " ", s or "")[:n]


def build(root: Path, state_dir: Path, store, since: str | None, title: str = "Crawl run") -> str:
    now = dt.datetime.now(dt.timezone.utc)
    root, state_dir = Path(root), Path(state_dir)
    prog = _load(state_dir / "progress.json", {})
    since_dt = None
    if since:
        try:
            since_dt = dt.datetime.fromisoformat(since.replace("Z", "+00:00"))
            if since_dt.tzinfo is None:
                since_dt = since_dt.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            since_dt = None
    ran = {}
    for sid, p in prog.items():
        lr = p.get("last_run")
        if not lr:
            continue
        try:
            t = dt.datetime.fromisoformat(lr)
        except ValueError:
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        if since_dt is None or t >= since_dt - dt.timedelta(minutes=5):
            ran[sid] = p
    out = [f"## {title}", ""]
    # ---- crawl
    by = Counter(outcome(p.get("status", "")) for p in ran.values())
    new = sum(int(p.get("new") or 0) for p in ran.values())
    seen = sum(int(p.get("seen") or 0) for p in ran.values())
    fetched = sum(int(p.get("fetched") or 0) for p in ran.values())
    out.append(f"**Crawl:** {len(ran)} sources ran · {new:,} new records of {seen:,} seen · {fetched:,} pages and files fetched")
    if by:
        out += ["", "| outcome | sources |", "|---|---:|"]
        out += [f"| {k} | {n} |" for k, n in by.most_common()]
    top = sorted(((int(p.get("new") or 0), sid) for sid, p in ran.items()), reverse=True)[:10]
    if top and top[0][0]:
        out += ["", "Most new records: " + ", ".join(f"{sid} ({n:,})" for n, sid in top if n)]
    needs = [(sid, p.get("status", "")) for sid, p in ran.items()
             if outcome(p.get("status", "")) in ("blocked by the site", "robots.txt disallows", "error")]
    if needs:
        out += ["", "<details><summary>Sources that need a person (%d)</summary>\n" % len(needs),
                "| source | what happened |", "|---|---|"]
        out += [f"| {sid} | {_cell(st)} |" for sid, st in sorted(needs)[:80]]
        out.append("\n</details>")
    # ---- subject research (counts only)
    rl = _load(state_dir / "research_last.json", None)
    if isinstance(rl, dict) and rl:
        added = rl.get("added") or {}
        out += ["", f"**Subject research:** {rl.get('researched', 0)} of {rl.get('due', 0)} due subjects"
                + (" · added " + ", ".join(f"{v:,} {k}" for k, v in sorted(added.items(), key=lambda kv: -kv[1]) if v)
                   if any(added.values()) else " · nothing new")]
    sp = _load(state_dir / "subject_progress.json", {})
    if sp:
        done = sum(1 for k, v in sp.items() if k.startswith("subj:") and v.get("last_ok"))
        never = sum(1 for k, v in sp.items() if k.startswith("subj:") and not v.get("last_ok"))
        out.append(f"Subjects researched at least once: {done:,}" + (f" · never yet: {never:,}" if never else ""))
    # ---- refused sources read from the Internet Archive
    if store is not None:
        try:
            rows = store.db.execute("SELECT v FROM kv WHERE k LIKE 'archive_src:%'").fetchall()
            if rows:
                stamps = [json.loads(r[0]) for r in rows]
                pages = sum(int(s.get("pages") or 0) for s in stamps)
                out += ["", f"**Internet Archive (refused sources):** {len(stamps)} sources read from existing copies · "
                        f"{pages:,} pages and documents"]
        except Exception:  # noqa: BLE001
            pass
    # ---- backfill
    bf = _load(state_dir / "backfill.json", None)
    if isinstance(bf, dict) and bf:
        m = now.strftime("%Y-%m")
        cfg = _load(root / "config" / "backfill.json", {})
        used = int((bf.get("months") or {}).get(m, 0))
        cap = cfg.get("month_minutes_cap", "?")
        state = "finished" if bf.get("done") else ("on" if cfg.get("enabled") else "off")
        out += ["", f"**Daytime backfill:** {state} · {bf.get('runs', 0)} runs so far · Actions minutes this month: "
                f"{used:,} of {cap}" + (f" · {bf.get('done_reason')}" if bf.get("done") else "")]
    # ---- blocked
    bl = _load(state_dir / "blocked.json", {})
    if bl:
        out += ["", f"**Blocked hosts (left alone until they expire):** {len(bl)} — "
                + ", ".join(sorted(bl)[:25]) + (" …" if len(bl) > 25 else "")]
    # ---- database
    if store is not None:
        try:
            total = store.total()
            kinds = store.counts("kind")
            today = now.date().isoformat()
            fresh = store.db.execute("SELECT count(*) FROM records WHERE first_seen >= ?", (today,)).fetchone()[0]
            out += ["", f"**Database:** {total:,} records ({fresh:,} first seen today) · "
                    + ", ".join(f"{v:,} {k}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])[:12])]
        except Exception:  # noqa: BLE001
            pass
    return "\n".join(out) + "\n"
