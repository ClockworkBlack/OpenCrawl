"""OpenCrawl 1.1: text cleanup, name and e-mail checks, source purges, reader upgrades, coverage, run summary, probe."""
import datetime as dt
import http.server
import json
import threading

import pytest

from opencrawl import coverage, summary
from opencrawl.personname import clean_email, clean_emails, plausible_person
from opencrawl.scheduler import Progress, due, stale_reader
from opencrawl.store import Record, Store, norm_published
from opencrawl.textfix import fix_text, fix_tree


# ----------------------------------------------------------------------------- text as people read it
def test_entities_mojibake_and_invisible_characters_are_repaired():
    assert fix_text("Ren&#233;e") == "Renée" and fix_text("the city&#39;s") == "the city's"
    assert fix_text("penalties&#8212;a fine") == "penalties—a fine" and fix_text("[&#8230;]") == "[…]"
    assert fix_text("RenÃ©e") == "Renée" and fix_text("Cityâ€™s") == "City’s"
    assert fix_text("Mc­Neal") == "McNeal" and fix_text("José São") == "José São"
    assert fix_text("&lt;script&gt;") == "&lt;script&gt;"           # never turned into markup
    assert fix_text("&amp;#8217;") == "’"                            # escaped twice
    for s in ("RenÃ©e", "a&amp;b", "plain"):
        assert fix_text(fix_text(s)) == fix_text(s)
    assert fix_tree({"a": ["Ren&#233;e", 3]}) == {"a": ["Renée", 3]}


def test_records_store_clean_text_and_iso_dates(tmp_path):
    r = Record("s", "page", "https://x.example/a", title="Council&#8217;s agenda", text="RenÃ©e spoke",
               published="Tue, 27 Oct 2026 15:05:21 -0500")
    assert r.title == "Council’s agenda" and r.text == "Renée spoke" and r.published.startswith("2026-10-27T15:05:21")
    assert norm_published("2026-10-27") == "2026-10-27" and norm_published("") is None and norm_published("soon") == "soon"
    store = Store(tmp_path / "data")
    store.add(r)
    store.flush()
    row = store.query("source_id='s'")[0]
    assert row["title"] == "Council’s agenda"
    store.close()


# ----------------------------------------------------------------------------- people and addresses
def test_a_name_is_a_persons_and_a_page_phrase_is_not():
    for ok in ("Jane Smith", "Dr. Maria de la Cruz", "John Q. Adams Jr.", "D'Jaris McNeal-Jones", "JOHN SMITH"):
        assert plausible_person(ok), ok
    for bad in ("Dear Families", "State University", "Administrative Assistant", "REQUEST TO APPEAR BEFORE",
                "Jane Smith is in", "Quick Links", "Hiring New", "Smith"):
        assert not plausible_person(bad), bad
    assert not plausible_person("West Point", place="City of West Point")


def test_email_addresses_are_cleaned_and_placeholders_refused():
    assert clean_email("mailto:%20Clerk@Example-City.org?subject=x") == "clerk@example-city.org"
    assert clean_email("//records@example-city.org.") == "records@example-city.org"
    assert clean_email("u003eclerk@example-city.org") == "clerk@example-city.org"
    assert clean_email("test@test.gov") == "" and clean_email("noreply@example-city.org") == ""
    assert clean_email("not an address") == ""
    assert clean_email("clerk@co.somewhere.wa.us") == "clerk@co.somewhere.wa.us"        # no home state: kept
    assert clean_email("clerk@co.somewhere.wa.us", home_state="CO") == ""               # another state's
    assert clean_email("clerk@town.co.us", home_state="CO") == "clerk@town.co.us"
    assert clean_emails(["a@x.org", "A@x.org", "test@test.gov"]) == ["a@x.org"]


# ----------------------------------------------------------------------------- purges
def test_a_source_listed_in_purge_yaml_is_removed_with_what_cited_it(tmp_path, monkeypatch):
    from opencrawl import cli, config

    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "purge.yaml").write_text(
        "- {source: wrong:legistar, reason: another city's portal, date: 2026-01-15}\n"
        "- {source: county:site, channel: api, reason: read a portal twice, date: 2026-01-15}\n")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    store = Store(tmp_path / "data")
    store.add(Record("wrong:legistar", "matter", "https://wrong.example/m/1", title="A matter"))
    store.add(Record("county:site", "matter", "https://portal.example/m/2", title="Twice", channel="api"))
    store.add(Record("county:site", "page", "https://county.example/", title="Home", text="home page", channel="html"))
    store.add(Record("subj:jane", "mention", "https://wrong.example/m/1", title="cites it",
                     meta={"source": "wrong:legistar"}))
    store.set_cursor("wrong:legistar", "matters", "2026-01-01")
    store.flush()
    assert cli.purge_sources(store, dry_run=True)["wrong:legistar"] == {"records": 1, "deleted": False}
    out = cli.purge_sources(store)
    assert out["wrong:legistar"]["deleted"] and out["wrong:legistar"]["records"] == 1
    assert out["wrong:legistar"]["citing_mentions"] == 1 and out["county:site (api)"]["records"] == 1
    assert not store.query("source_id='wrong:legistar'") and not store.cursors("wrong:legistar")
    assert [r["kind"] for r in store.query("source_id='county:site'")] == ["page"]      # the site's own pages stay
    assert not store.query("source_id='subj:jane'")
    assert cli.purge_sources(store)["wrong:legistar"] == {"records": 0, "deleted": False}   # a second run: nothing
    store.close()


# ----------------------------------------------------------------------------- reader upgrades
def test_a_source_completed_by_an_older_reader_is_due_at_once(tmp_path, monkeypatch):
    import sys
    import types

    from opencrawl.adapters import ADAPTERS, register

    mod = types.ModuleType("deeper")
    mod.NAME, mod.VERSION = "deeperportal", "2"
    register(mod)
    sys.modules["deeper"] = mod
    try:
        now = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
        yesterday = (now - dt.timedelta(days=1)).isoformat()
        prog = Progress(tmp_path / "p.json")
        src = {"id": "x:deeperportal", "tier": "c", "endpoint": "deeperportal:client", "url": "https://x.example/"}
        prog.update(src["id"], last_ok=yesterday, last_run=yesterday, status="ok", reader="1")
        assert stale_reader(src, prog.get(src["id"]))
        assert [s["id"] for s in due([src], prog, now=now)] == ["x:deeperportal"]        # monthly, yet due now
        prog.update(src["id"], reader="2")
        assert not due([src], prog, now=now)
        site = {"id": "x:site", "tier": "c", "url": "https://x.example/"}
        prog.update("x:site", last_ok=yesterday, last_run=yesterday, status="ok")
        assert not stale_reader(site, prog.get("x:site")) and not due([site], prog, now=now)
    finally:
        ADAPTERS.pop("deeperportal", None)
        sys.modules.pop("deeper", None)


# ----------------------------------------------------------------------------- coverage and summary
def test_coverage_counts_and_flags_what_shrank(tmp_path):
    cfg = {"state_dir": tmp_path / "state", "data_dir": tmp_path / "data"}
    (tmp_path / "state").mkdir()
    store = Store(tmp_path / "data")
    for i in range(3):
        store.add(Record("a:site", "page", f"https://a.example/{i}", title=f"p{i}", text="x" * 50, target="a"))
    store.flush()
    tg = [{"id": "a"}, {"id": "b"}]
    srcs = [{"id": "a:site"}, {"id": "b:site"}]
    (tmp_path / "state" / "progress.json").write_text(json.dumps({
        "a:site": {"status": "ok"}, "b:site": {"status": "blocked: https://b.example: HTTP 403 bot-protection challenge",
                                                "stalled": 0}}))
    first = coverage.run(cfg, store, tg, srcs)
    assert first["records"] == 3 and first["targets_with_records"] == 1
    md = (tmp_path / "data" / "coverage.md").read_text()
    assert "1 targets have no records yet" in md and "refused or failed" in md
    store.erase("url=?", ("https://a.example/0",))
    coverage.run(cfg, store, tg, srcs)
    md = (tmp_path / "data" / "coverage.md").read_text()
    assert "records of kind `page` shrank: 3 → 2" in md
    assert json.loads((tmp_path / "state" / "coverage.json").read_text())["kinds"] == {"page": 2}
    store.close()


def test_run_summary_counts_outcomes_and_names_no_subject(tmp_path):
    st = tmp_path / "state"
    st.mkdir()
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    (st / "progress.json").write_text(json.dumps({
        "a:site": {"last_run": now, "status": "ok", "new": 5, "seen": 9, "fetched": 4},
        "b:site": {"last_run": now, "status": "stopped: robots.txt disallows https://b.example/"},
        "old:site": {"last_run": "2020-01-01T00:00:00+00:00", "status": "ok", "new": 99}}))
    (st / "subject_progress.json").write_text(json.dumps({"subj:jane-doe": {"last_ok": now}, "subj:john-roe": {}}))
    (st / "research_last.json").write_text(json.dumps({"researched": 1, "due": 2, "added": {"article": 3}}))
    md = summary.build(tmp_path, st, None, since=now)
    assert "2 sources ran · 5 new records of 9 seen" in md and "robots.txt disallows" in md
    assert "Subjects researched at least once: 1 · never yet: 1" in md and "added 3 article" in md
    assert "jane" not in md and "john" not in md and "old:site" not in md


# ----------------------------------------------------------------------------- probe
class _Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/robots.txt":
            body, ctype = b"User-agent: *\nDisallow: /private\n", "text/plain"
        elif self.path.startswith("/api"):
            body, ctype = json.dumps({"value": [{"id": 1, "files": [{"url": "/a.pdf"}]}, {"id": 2}]}).encode(), "application/json"
        else:
            body = (b"<html><body><a href='/minutes'>Minutes</a><form action='/search' method='post'>"
                    b"<input name='q'><select name='year'></select></form><p>Agenda for the council</p></body></html>")
            ctype = "text/html"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def site():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_probe_writes_what_the_crawler_sees_and_respects_robots(tmp_path, site):
    from opencrawl.fetch import Fetcher
    from opencrawl.probe import probe

    f = Fetcher("OpenCrawl/1.1 (+https://github.com/your-org/your-repo)", tmp_path / "state", min_interval=0,
                sleep=lambda _: None)
    rows = probe(f, [site + "/", site + "/api/items", site + "/private/x"], tmp_path / "out", log=lambda *_: None,
                 grep="council")
    page, api, private = rows
    links = json.loads((tmp_path / "out" / "00" / "links.json").read_text())
    assert page["status"] == 200 and links["forms"][0]["fields"] == ["q", "year"] and site + "/minutes" in links["links"]
    assert page["matches"] and "Agenda for the council" in page["matches"][0]
    assert api["shape"]["list"] == "value" and api["shape"]["count"] == 2 and "files" in api["shape"]["nested"]
    assert private["refused"].startswith("Disallowed")
    assert json.loads((tmp_path / "out" / "summary.json").read_text())[0]["url"] == site + "/"
