"""robots.txt read the way RFC 9309 says (opencrawl/polite.py Robots), and what is and is not a refusal."""
import requests

from opencrawl.polite import Robots, RobotsCache

UA = "OpenCrawl/1.1 (+https://github.com/your-org/your-repo)"


def ok(text, path, ua=UA):
    return Robots(text, ua).allowed("https://x.gov" + path)


def test_the_longest_rule_decides_and_allow_wins_a_tie():
    closed_but_agendas = "User-agent: *\nDisallow: /\nAllow: /agendas/\n"
    assert ok(closed_but_agendas, "/agendas/2026.pdf") and not ok(closed_but_agendas, "/") and not ok(closed_but_agendas, "/staff")
    open_but_private = "User-agent: *\nAllow: /\nDisallow: /private/\n"        # the first rule used to win: /private/ was read
    assert ok(open_but_private, "/council") and not ok(open_but_private, "/private/x")
    assert ok("User-agent: *\nDisallow: /page\nAllow: /page\n", "/page")


def test_wildcards_and_end_anchors_are_obeyed():
    t = "User-agent: *\nDisallow: /*.pdf$\nDisallow: /*?print=\nDisallow: /search*results\nAllow: /docs/*.pdf$\n"
    assert not ok(t, "/files/a.pdf") and ok(t, "/files/a.pdf?download=1") and ok(t, "/files/a.pdfx")
    assert not ok(t, "/news/item?print=1") and ok(t, "/news/item")
    assert not ok(t, "/search/all/results/2") and ok(t, "/docs/minutes.pdf")


def test_blank_lines_do_not_end_a_group_and_a_bom_or_comment_is_not_a_rule():
    t = "﻿User-agent: *\n\n# keep out\nDisallow: /wp-admin/   # the admin pages\n\nDisallow: /index.php\n"
    assert not ok(t, "/wp-admin/x") and not ok(t, "/index.php/2026/notice") and ok(t, "/council")


def test_our_own_group_replaces_the_general_one_and_only_our_name_is_ours():
    t = ("User-agent: *\nDisallow: /\n\nUser-agent: OpenCrawl\nDisallow: /staff/\n\n"
         "User-agent: crawler\nDisallow: /\n\nUser-agent: OpenCrawlBot\nDisallow: /\n")
    assert ok(t, "/council") and not ok(t, "/staff/list")              # ours, not `*`, not "crawler", not a longer name
    assert not ok(t, "/council", ua="OtherBot/1")
    both = "User-agent: opencrawl\nDisallow: /a\n\nUser-agent: OPENCRAWL\nDisallow: /b\n"
    assert not ok(both, "/a") and not ok(both, "/b") and ok(both, "/c")  # two groups for one name are one group
    shared = "User-agent: Googlebot\nUser-agent: OpenCrawl\nDisallow: /x\nCrawl-delay: 7\n"
    r = Robots(shared, UA)
    assert not r.allowed("https://x.gov/x") and r.delay == 7.0


def test_empty_disallow_no_rules_and_robots_txt_itself():
    assert ok("User-agent: *\nDisallow:\n", "/anything") and ok("", "/anything")
    assert ok("User-agent: *\nDisallow: /\n", "/robots.txt")
    assert ok("<html><body><h1>Page not found</h1><p>Disallowed? No: this is a web page.</p></body></html>", "/council")
    assert not ok("User-agent: *\nDisallow: /a%2fb\n", "/a%2Fb") and not ok("User-agent: *\nDisallow: /caf%C3%A9\n", "/caf%c3%a9")


def test_crawl_delay_and_sitemaps():
    rc = RobotsCache(lambda url: (200, "Sitemap: https://x.gov/sitemap.xml\nUser-agent: *\nCrawl-delay: 30\nDisallow: /p\n"), UA,
                     warn=lambda *_: None)
    assert rc.crawl_delay("https://x.gov/a") == 30.0 and rc.sitemaps("https://x.gov/") == ["https://x.gov/sitemap.xml"]
    big = RobotsCache(lambda url: (200, "User-agent: *\nCrawl-delay: 600\n"), UA, warn=lambda *_: None)
    assert big.crawl_delay("https://x.gov/a") == 600.0                  # obeyed as written


def test_a_4xx_robots_is_no_robots_and_a_429_or_5xx_is_a_short_hold():
    for status in (401, 403, 404, 410):
        rc = RobotsCache(lambda url, s=status: (s, "<h1>Forbidden</h1>"), UA, warn=lambda *_: None)
        assert rc.allowed("https://x.gov/council") and not rc.failures, status
    for status in (429, 500, 503):
        rc = RobotsCache(lambda url, s=status: (s, ""), UA, warn=lambda *_: None)
        assert not rc.allowed("https://x.gov/council") and "unreachable" in rc.why("https://x.gov/council"), status


def test_a_dropped_connection_on_robots_is_tried_once_more():
    calls = []

    def get(url):
        calls.append(url)
        if len(calls) == 1:
            raise requests.ConnectionError("Connection aborted: RemoteDisconnected")
        return 200, "User-agent: *\nDisallow: /private\n"
    rc = RobotsCache(get, UA, warn=lambda *_: None)
    assert rc.allowed("https://x.gov/council") and len(calls) == 2

    gone = []

    def dead(url):
        gone.append(url)
        raise requests.ConnectionError("NameResolutionError: Failed to resolve 'x.gov'")
    rc2 = RobotsCache(dead, UA, warn=lambda *_: None)
    assert not rc2.allowed("https://x.gov/") and len(gone) == 1         # no such host: not asked twice




def test_transient_robots_error_is_retried_soon():
    answers = [(599, ""), (200, "User-agent: *\nDisallow: /private\n")]
    calls = []

    def get(url):
        calls.append(url)
        return answers.pop(0) if answers else (200, "User-agent: *\nAllow: /\n")
    clock = {"t": 1000.0}
    rc = RobotsCache(get, "OpenCrawl/1.1", error_ttl=120, warn=lambda *_: None)
    import opencrawl.polite as polite
    real = polite.time.time
    polite.time.time = lambda: clock["t"]
    try:
        assert not rc.allowed("https://api.example.org/api/x")          # unreadable: disallowed for now
        assert rc.failures == {"https://api.example.org": 599}
        clock["t"] += 60
        assert not rc.allowed("https://api.example.org/api/x") and len(calls) == 1   # still inside the short hold
        clock["t"] += 61
        assert rc.allowed("https://api.example.org/api/x") and len(calls) == 2       # asked again, now readable
        assert not rc.allowed("https://api.example.org/private/x")
        clock["t"] += 3600
        assert rc.allowed("https://api.example.org/api/x") and len(calls) == 2       # a good answer holds for the day
    finally:
        polite.time.time = real


def test_forbidden_robots_is_no_robots():
    """RFC 9309 2.3.1.3: a 4xx answer (401 and 403 too) means the file is unavailable and the site is open. It was
    read as "disallow everything" by OpenCrawl 1.0."""
    rc = RobotsCache(lambda url: (403, ""), "OpenCrawl/1.1", warn=lambda *_: None)
    assert rc.allowed("https://x.example/") and not rc.failures and rc.unavailable == {"https://x.example": 403}


# ----------------------------------------------------------------------------- refusals and archive copies
import http.server  # noqa: E402
import threading  # noqa: E402

import pytest  # noqa: E402

from opencrawl.blocked import Blocked, challenge_copy, is_archive_copy, looks_blocked, replayed  # noqa: E402
from opencrawl.fetch import Fetcher  # noqa: E402

FORBIDDEN = b"<html><head><title>403 Forbidden</title></head><body><h1>Forbidden</h1></body></html>"
CHALLENGE = b"<html><head><title>Just a moment...</title></head><body><div class='cf-chl'>challenge-platform</div></body></html>"
ROUTES: dict = {}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        status, body = ROUTES.get(self.path, (200, b"<html><body><p>" + b"Council minutes. " * 30 + b"</p></body></html>"))
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def site():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    ROUTES.clear()


def test_a_forbidden_robots_txt_alone_does_not_close_the_site(tmp_path, site):
    ROUTES["/robots.txt"] = (403, FORBIDDEN)
    f = Fetcher(UA, tmp_path / "state", min_interval=0, sleep=lambda _: None)
    assert f.get(site + "/council").status == 200
    assert not f.blocklist.data


def test_a_challenge_in_place_of_robots_txt_is_a_refusal(tmp_path, site):
    ROUTES["/robots.txt"] = (403, CHALLENGE)
    f = Fetcher(UA, tmp_path / "state", min_interval=0, sleep=lambda _: None)
    with pytest.raises(Blocked):
        f.get(site + "/council")
    assert any("challenge" in v["reason"] for v in f.blocklist.data.values())


def test_a_copy_of_a_challenge_page_is_not_the_archive_refusing_us():
    copy = "https://web.archive.org/web/20240527000000id_/https://portal.example.org/list"
    shell = b"<html><body>Request unsuccessful. Incapsula incident ID: 77</body></html>"
    assert is_archive_copy(copy) and not is_archive_copy("https://web.archive.org/cdx/search/cdx")
    assert looks_blocked(200, shell, copy) is None                       # the copied site's challenge of another day
    assert looks_blocked(200, shell, "https://portal.example.org/list")  # the live site serving it: a refusal
    assert looks_blocked(403, CHALLENGE, copy, {"Memento-Datetime": "x"}) is None and replayed({"X-Archive-Orig-Server": "a"})
    assert looks_blocked(403, CHALLENGE, copy)                           # the Archive's own 403 (no replay mark)
    assert challenge_copy(shell) and not challenge_copy(b"<html><body>" + b"A real page about the council. " * 50 + b"</body></html>")
    assert looks_blocked(403, b"error code: 1020")                       # Cloudflare's bare refusal


def test_a_block_entry_can_hold_for_its_own_time(tmp_path):
    from opencrawl.blocked import BlockList

    bl = BlockList(tmp_path / "blocked.json", ttl_days=7)
    bl.add("https://slow.example.org/x", "HTTP 403 access denied", ttl_days=0.000001)
    import time as _t
    _t.sleep(0.2)
    assert bl.is_blocked("https://slow.example.org/y") is None           # its own short hold has passed
    bl.add("https://firm.example.org/x", "HTTP 403 bot-protection challenge")
    assert bl.is_blocked("https://firm.example.org/y")
