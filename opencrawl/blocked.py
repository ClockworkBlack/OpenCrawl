"""What happens when a site won't let crawlers in.

Some hosts (Municode's code library, for one) sit behind bot protection that
answers every automated request with a challenge page. The crawler does not
try to defeat that; it would be unauthorized access, and it would get the
project's addresses banned everywhere the same protection is used. Instead:

  1. the host goes on a block list (state/blocked.json) for `ttl_days`, so the
     crawler stops hitting it immediately and spends the budget elsewhere;
  2. each blocked source is re-routed to the next best place the same records
     live (ALTERNATIVES below), when one is known;
  3. what can't be re-routed becomes a manual task (`opencrawl tasks`): a short
     list of URLs to capture by hand and feed to `opencrawl ocr`, plus (for
     government targets) a ready-to-send public records request for the clerk,
     since a code of ordinances is a public record the government must provide.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

CHALLENGE_MARKERS = (
    "cf-chl", "challenge-platform", "cf-browser-verification", "Access blocked",
    "Just a moment...", "__cf_chl", "Attention Required! | Cloudflare", "px-captcha", "_Incapsula_Resource",
    "distil_r_captcha", "Request unsuccessful. Incapsula", "awswaf", "DataDome", "Sorry, you have been blocked",
)
CLOUDFLARE_CODE = re.compile(r"error code: 10\d\d\b")     # Cloudflare's bare refusals ("error code: 1020": access denied by a rule)

# A copy of a page kept by the Internet Archive (opencrawl/wayback.py RAW and SHOW). What it holds is the page as that
# day's visitor got it, and for a site behind a firewall that is often the firewall's challenge page. That is the
# copied site refusing the Archive's crawler on that day, not the Archive refusing this one: judged as the Archive's
# own, one such copy would put web.archive.org on the block list for a week and switch off every reader of archived
# copies. The Archive's own refusals are a 429 or a 5xx (opencrawl/wayback.py switches off for the run on those) or a
# plain 403.
ARCHIVE_COPY = re.compile(r"^https?://web\.archive\.org/web/\d{4,14}(?:[a-z]{2}_)?/\S", re.I)
ARCHIVE_HOSTS = ("web.archive.org",)
# a page that is only a firewall's challenge or refusal, by what it says near its top (a copy is read for these whatever
# status it came with): the copy is passed over and an older one tried
CHALLENGE_PAGE = re.compile(r"request unsuccessful\. incapsula|incapsula incident|pardon our interruption|"
                            r"attention required! \| cloudflare|just a moment\.\.\.|checking your browser before|"
                            r"verify you are human|are you a robot|px-captcha|sorry, you have been blocked|"
                            r"the requested url was rejected|request rejected", re.I)
# Imperva's script is on every page of a site behind it, the real ones too: it marks a challenge only on a page that
# says next to nothing else
IMPERVA_SCRIPT = re.compile(r"_incapsula_resource", re.I)
_NOT_TEXT = re.compile(r"<script\b.*?</script>|<style\b.*?</style>|<[^>]+>", re.S | re.I)
REPLAY_HEADERS = ("memento-datetime",)          # the Archive's own mark on a copy it replays (and x-archive-orig-*)


def is_archive_copy(url: str) -> bool:
    return bool(ARCHIVE_COPY.match(url or ""))


def replayed(headers) -> bool:
    """Do an answer's headers say it is a copy the Archive replays (Memento-Datetime, X-Archive-Orig-...)? Its own
    refusals and error pages carry neither."""
    return any(str(k).lower() in REPLAY_HEADERS or str(k).lower().startswith("x-archive-orig-") for k in (headers or {}))


def challenge_copy(text) -> bool:
    """Is this copy of a page its site's firewall challenge, not the page? Short pages only: a real page can quote
    these words, a challenge shell is little else. (Text, or a file's bytes: a PDF or a zip is never one.)"""
    if isinstance(text, (bytes, bytearray)):
        if len(text) >= 20000:
            return False
        text = bytes(text).decode("utf-8", "replace")
    t = text or ""
    if len(t) >= 20000:
        return False
    if CHALLENGE_PAGE.search(t[:6000]):
        return True
    return bool(IMPERVA_SCRIPT.search(t[:6000])) and len(_NOT_TEXT.sub(" ", t).split()) < 40


# where else the same records live, by blocked host
ALTERNATIVES = {
    "library.municode.com": [
        "the target's own website (many post the code or recent ordinances as PDFs; the :site source picks those up)",
        "eCode360 or American Legal, if the target also publishes there (the seed step records those links)",
        "an open records request to the city/county clerk for the current code (template in data/manual_tasks.md)",
        "manual capture: open the Municode page in a browser, save/print to PDF, run `opencrawl ocr` on it",
    ],
    "api.municode.com": ["same as library.municode.com"],
    "query.wikidata.org": ["run `opencrawl seed` from the crawler itself (its honest User-Agent is what Wikimedia asks for); "
                           "requests through shared/rotating proxies are refused"],
}

RECORDS_REQUEST = """Subject: Public Records Request - current Code of Ordinances ({name})

To the Records Custodian / Clerk, {name}:

Under {law}{citation}, I request an electronic copy of the current, complete
Code of Ordinances of {name}, including the charter, all codified ordinances
and any ordinances adopted since the last codification supplement. A PDF or
Word file is preferred; a link to a download is fine. If any part of this
request will cost more than $25 to fulfill, please let me know before
proceeding.

{deadline_line}Thank you.

{requester}
"""


class Blocked(Exception):
    def __init__(self, host: str, reason: str):
        super().__init__(f"{host}: {reason}")
        self.host, self.reason = host, reason


def looks_blocked(status: int, body: bytes | str, url: str = "", headers=None) -> str | None:
    """Reason string if this response is a bot-protection challenge, else None. `url`: the address asked for; when it
    is a copy kept by the Internet Archive, a challenge in its body is the copied site's, of another day and another
    crawler (ARCHIVE_COPY above), and is no refusal by the host that served the copy. That holds for a copy served
    as a page (200), and for one replayed with its own refusal's status (a saved 403) when the answer's `headers` say
    it is a replay; a 403, 429 or 503 at a copy's address without that mark is the Archive's own answer."""
    text = body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else body
    head = text[:6000]
    copy = is_archive_copy(url) and (status == 200 or replayed(headers))
    if not copy and status in (401, 403, 429, 503) and (any(m in head for m in CHALLENGE_MARKERS) or CLOUDFLARE_CODE.search(head)):
        return f"HTTP {status} bot-protection challenge"
    if not copy and status == 200 and len(text) < 4000 and ("_Incapsula_Resource" in head or "Request unsuccessful. Incapsula" in head):
        return "HTTP 200 bot-protection challenge (Imperva)"   # a short challenge shell served as a normal page
    if not copy and status == 403 and len(head) < 2000 and re.search(r"access (denied|blocked)|forbidden", head, re.I):
        return "HTTP 403 access denied"
    return None


class BlockList:
    def __init__(self, path: Path, ttl_days: int = 7):
        self.path = Path(path)
        self.ttl = dt.timedelta(days=ttl_days)
        self._lock = threading.Lock()
        self.data: dict[str, dict] = json.loads(self.path.read_text()) if self.path.exists() else {}

    @staticmethod
    def host(url: str) -> str:
        return urlsplit(url).netloc.lower()

    def is_blocked(self, url: str) -> dict | None:
        h = self.host(url)
        rec = self.data.get(h)
        if not rec:
            return None
        ttl = dt.timedelta(days=float(rec["ttl_days"])) if rec.get("ttl_days") else self.ttl
        if dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(rec["last_seen"]) > ttl:
            return None  # expired: try again
        return rec

    def add(self, url: str, reason: str, source_id: str | None = None, ttl_days: float | None = None) -> dict:
        """`ttl_days`: how long this entry holds when not the list's own time (a block worked out by counting plain
        refusals can be tried again after a day; a challenge or a refused front door keeps the list's own)."""
        from . import redact

        url, reason = redact.url(url), redact.text(reason)
        h = self.host(url)
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        with self._lock:
            rec = self.data.setdefault(h, {"first_seen": now, "count": 0, "urls": [], "sources": []})
            rec.update(reason=reason, last_seen=now, count=rec["count"] + 1)
            if ttl_days:
                rec["ttl_days"] = ttl_days
            else:
                rec.pop("ttl_days", None)
            if url not in rec["urls"]:
                rec["urls"] = (rec["urls"] + [url])[-20:]
            if source_id and source_id not in rec["sources"]:
                rec["sources"].append(source_id)
            rec["alternatives"] = ALTERNATIVES.get(h.removeprefix("www."), [
                "check whether the site offers an API, RSS feed or bulk download (the discover step tries these)",
                "manual capture + `opencrawl ocr`, or an open records request (template in data/manual_tasks.md)"])
            self._save()
        return rec

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=2))
        tmp.replace(self.path)

    def note_source(self, host: str, source_id: str):
        with self._lock:
            rec = self.data.get(host)
            if rec is not None and source_id not in rec["sources"]:
                rec["sources"].append(source_id)
                self._save()

    def clear(self, host: str):
        with self._lock:
            if self.data.pop(host, None) is not None:
                self._save()


def records_request_template(name: str = "<jurisdiction>", requester: str = "[your name / organization]",
                             law: dict | None = None) -> str:
    """The request letter with the configured law filled in (settings.yaml `openrecords:` law / citation / response_days)."""
    law = law or {}
    days = int(law.get("response_days") or 0)
    deadline_line = f"The law asks for a response within {days} business day{'s' if days != 1 else ''}. " if days else ""
    return RECORDS_REQUEST.format(name=name, requester=requester, law=law.get("law") or "the applicable public records law",
                                  citation=f" ({law['citation']})" if law.get("citation") else "", deadline_line=deadline_line)


def manual_tasks_md(blocklist: BlockList, targets: list[dict], requester: str = "[your name / organization]",
                    law: dict | None = None) -> str:
    """Markdown checklist of what needs a human: blocked code libraries, targets with no website, etc."""
    jurisdictions = [t for t in targets if t.get("fips") or t.get("kind") in
                     ("county", "city", "town", "consolidated", "school_district", "village", "borough", "township")]
    lines = ["# Manual tasks", "", "Generated by `opencrawl tasks`. Things the crawler can't do by itself.", ""]
    if blocklist.data:
        lines += ["## Blocked hosts", ""]
        for host, rec in sorted(blocklist.data.items()):
            lines.append(f"### {host}")
            lines.append(f"- reason: {rec['reason']} (seen {rec['count']}x, last {rec['last_seen'][:10]})")
            lines.append("- what to do instead:")
            lines += [f"  - {a}" for a in rec.get("alternatives", [])]
            if rec.get("sources"):
                lines.append("- affected sources: " + ", ".join(rec["sources"]))
            if rec.get("urls"):
                lines.append("- capture by hand, then `opencrawl ocr <file> --source <target> --kind document --url <url>`:")
                lines += [f"  - {u}" for u in rec["urls"]]
            lines.append("")
    municode_only = [j for j in jurisdictions
                     if not any(j.get("portals", {}).get(k) for k in ("ecode360", "amlegal")) and j.get("municode")]
    if municode_only:
        lines += ["## Codes of ordinances (Municode)", "",
                  f"Municode blocks crawlers. {len(municode_only)} jurisdictions have a confirmed Municode code link and no "
                  "other code library on record. Capture by hand (`opencrawl ocr`) or send the records request below. "
                  "Jurisdictions not listed here have no confirmed code link yet; `opencrawl seed` records one when the "
                  "official website links to it.", ""]
        for j in sorted(municode_only, key=lambda x: -(x.get("population") or 0)):
            lines.append(f"- [ ] {j['name']} (pop. {j.get('population') or '?'}): {j['municode']}")
        lines.append("")
    no_site = [t for t in targets if not t.get("website") and t.get("enabled") is not False]
    if no_site and not any(t.get("checked_at") for t in targets):
        lines += ["## No websites yet", "", f"None of the {len(targets)} targets has been seeded: run `opencrawl seed` first.", ""]
    elif no_site:
        lines += ["## No website found", "", "Add one in config/overrides.yaml (or targets.yaml) if it exists.", ""]
        lines += [f"- [ ] {t['name']} ({t.get('kind', 'target')}" + (f", pop. {t.get('population') or '?'}" if t.get("population") else "") + ")"
                  for t in no_site]
        lines.append("")
    if jurisdictions:
        lines += ["## Public records request template", "", "```", records_request_template(requester=requester, law=law), "```"]
    return "\n".join(lines)
