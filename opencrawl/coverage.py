"""Is the data filling? (`opencrawl coverage`): what the database holds, compared with the last time it was counted.

A gap is otherwise found only by auditing the database by hand (a portal that stopped answering weeks ago, a target
whose sources all refuse the crawler, a kind of record that shrank after a purge). This counts, after every run:

  records by kind               flagged when a kind shrank since the last count
  targets                       with records, without any (flagged), and per target the kinds it has
  sources by outcome            ok, partial, blocked, robots.txt, error, never run (from state/progress.json)
  sources stuck                 partial several runs in a row with nothing new
  refused sources read from the Internet Archive's copies
  subjects researched           (research module) at least once / never

and writes
  state/coverage.json   the counts (kept between runs: the comparison's baseline)
  data/coverage.md      the report, with what each flag means

Counts only: no subject is named, so the report can go in a public log.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import Counter, defaultdict
from pathlib import Path

from .summary import outcome

STUCK_RUNS = 3          # partial this many runs in a row with nothing new: a person should look


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def count(store, state_dir: Path, targets: list[dict], sources: list[dict]) -> dict:
    state_dir = Path(state_dir)
    kinds = store.counts("kind", "source_id NOT LIKE 'subj:%'") if store is not None else {}
    by_target: dict[str, Counter] = defaultdict(Counter)
    if store is not None:
        for t, k, n in store.db.execute("SELECT target, kind, count(*) FROM records WHERE target != '' AND "
                                        "source_id NOT LIKE 'subj:%' GROUP BY target, kind").fetchall():
            by_target[t][k] = n
    prog = _load(state_dir / "progress.json", {})
    outcomes = Counter(outcome((prog.get(s["id"]) or {}).get("status", "")) for s in sources)
    stuck = sorted(s["id"] for s in sources if int((prog.get(s["id"]) or {}).get("stalled") or 0) >= STUCK_RUNS)
    archived = 0
    if store is not None:
        archived = store.db.execute("SELECT count(*) FROM kv WHERE k LIKE 'archive_src:%'").fetchone()[0]
    sp = _load(state_dir / "subject_progress.json", {})
    enabled = [t for t in targets if t.get("enabled") is not False]
    return {
        "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "records": int(sum(kinds.values())),
        "kinds": dict(sorted(kinds.items())),
        "targets": len(enabled),
        "targets_with_records": sum(1 for t in enabled if by_target.get(t["id"])),
        "targets_without_records": sorted(t["id"] for t in enabled if not by_target.get(t["id"])),
        "target_kinds": {t: dict(c) for t, c in sorted(by_target.items())},
        "sources": len(sources),
        "source_outcomes": dict(outcomes),
        "sources_stuck": stuck,
        "archive_sources_read": int(archived),
        "subjects_researched": sum(1 for k, v in sp.items() if k.startswith("subj:") and v.get("last_ok")),
        "subjects_never": sum(1 for k, v in sp.items() if k.startswith("subj:") and not v.get("last_ok")),
    }


def flags(now: dict, before: dict | None) -> list[str]:
    out = []
    before = before or {}
    for k, n in (before.get("kinds") or {}).items():
        if now["kinds"].get(k, 0) < n:
            out.append(f"records of kind `{k}` shrank: {n:,} → {now['kinds'].get(k, 0):,}")
    if before.get("records") and now["records"] < before["records"]:
        out.append(f"the database shrank: {before['records']:,} → {now['records']:,} records")
    if now["targets_without_records"]:
        out.append(f"{len(now['targets_without_records'])} targets have no records yet")
    if now["sources_stuck"]:
        out.append(f"{len(now['sources_stuck'])} sources stuck: partial {STUCK_RUNS}+ runs in a row with nothing new")
    bad = sum(now["source_outcomes"].get(k, 0) for k in ("blocked by the site", "robots.txt disallows", "error"))
    if bad:
        out.append(f"{bad} sources refused or failed on their last run (`opencrawl tasks`, `opencrawl archive refused`)")
    return out


def report(now: dict, before: dict | None) -> str:
    before = before or {}
    lines = ["# Coverage", "", f"Counted {now['at']}" + (f"; compared with {before['at']}" if before.get("at") else ""), ""]
    fl = flags(now, before)
    lines += ["## Flags", ""] + ([f"- {f}" for f in fl] or ["- none"]) + [""]
    lines += ["## Records by kind", "", "| kind | records | change |", "|---|---:|---:|"]
    for k, n in sorted(now["kinds"].items(), key=lambda kv: -kv[1]):
        d = n - (before.get("kinds") or {}).get(k, 0)
        lines.append(f"| {k} | {n:,} | {d:+,} |")
    lines += ["", "## Targets", "", f"{now['targets_with_records']:,} of {now['targets']:,} targets have records."]
    if now["targets_without_records"]:
        lines += ["", "Without any yet: " + ", ".join(now["targets_without_records"][:200])
                  + (" …" if len(now["targets_without_records"]) > 200 else "")]
    lines += ["", "## Sources", "", "| last outcome | sources |", "|---|---:|"]
    lines += [f"| {k} | {n:,} |" for k, n in sorted(now["source_outcomes"].items(), key=lambda kv: -kv[1])]
    if now["sources_stuck"]:
        lines += ["", "Stuck (a page crawl that never gets below the site's top pages, a portal that changed): "
                  + ", ".join(now["sources_stuck"][:100])]
    lines += ["", f"Refused sources read from the Internet Archive's copies: {now['archive_sources_read']:,}"]
    if now["subjects_researched"] or now["subjects_never"]:
        lines += ["", "## Subjects", "", f"Researched at least once: {now['subjects_researched']:,} · never yet: "
                  f"{now['subjects_never']:,}"]
    lines += ["", "## What the flags mean", "",
              "- *shrank*: records were deleted (a purge, an erasure, `privacy.retention_days`) or a merge lost data; "
              "check `config/purge.yaml` and the last merge.",
              "- *no records yet*: the target was never seeded, has no website, or every source refuses the crawler.",
              "- *stuck*: give the source a sitemap, a feed, `include` rules or a pinned channel in `config/sources.yaml`.",
              "- *refused or failed*: `opencrawl tasks` lists what needs a person; `opencrawl archive refused` reads "
              "the Internet Archive's existing copies of refusing public sites.", ""]
    return "\n".join(lines)


def run(cfg: dict, store, targets: list[dict], sources: list[dict]) -> dict:
    state_dir, data_dir = Path(cfg["state_dir"]), Path(cfg["data_dir"])
    before = _load(state_dir / "coverage.json", None)
    now = count(store, state_dir, targets, sources)
    data_dir.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "coverage.md").write_text(report(now, before), encoding="utf-8")
    tmp = state_dir / "coverage.json.tmp"
    tmp.write_text(json.dumps(now, indent=1))
    tmp.replace(state_dir / "coverage.json")
    return {"records": now["records"], "targets_with_records": now["targets_with_records"], "targets": now["targets"],
            "flags": len(flags(now, before))}
