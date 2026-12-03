# Changelog

## 1.1.0 (2026-12-03)

What the crawler this project grew from has learned since 1.0, made general: nothing here is specific to one place,
one site or one person, and nothing identifies who runs it.

### New
- **Internet Archive copies of refusing sources** (`opencrawl archive refused`, `opencrawl/archive_sources.py`,
  `opencrawl/wayback.py`). A public source that refuses the crawler (a 403, a bot-protection challenge, a robots.txt
  refusal) is read from the copies the Internet Archive already holds: the newest capture of each of its pages and
  PDFs within `archive.recent_days`, agendas, minutes and other hot-link pages first, its own include/exclude rules
  applied, at most `archive.pages_per_source`, again after `archive.recheck_days`. One request every 4 s; the first
  429 or refusal stops the step for the run; no retry after a 429. Never Save Page Now, never a login or paywall,
  never a challenge solved. A capture that is the site's own challenge page is passed over. Settings: `archive:`;
  workflow variable `ARCHIVE_MINUTES`. See [`docs/archive.md`](docs/archive.md).
- **`opencrawl probe URL...`**: a site as the crawler sees it, for building or fixing an adapter: raw answer, links,
  forms and their fields, an API answer's shape, where a pattern occurs (`--grep`), and with `--browser` the rendered
  page and the requests its scripts made, through the locked-down browser.
- **`opencrawl summary`**: one Markdown page about a run (outcomes, sources that need a person, research yield,
  archive reads, backfill, blocked hosts, database growth). The workflow adds it to the job summary.
- **`opencrawl coverage`**: *is the data filling?* Counts by kind and target, compared with the last run;
  `data/coverage.md` flags kinds that shrank, targets with no records and sources stuck (partial three runs in a row
  with nothing new).
- **Source purges** (`config/purge.yaml`, `opencrawl purge --sources [--dry-run]`): a source removed for cause, with
  the reason; its records are overwritten, with the research mentions that cited them, its cursors and frontier rows.
  `channel:` limits it to what one channel read. The workflow runs it after merging.
- **Reader upgrades**: an adapter may declare `VERSION`; when it is raised, every source it completed under the older
  version is due at once and read from the start (`opencrawl/scheduler.py` `READER_VERSIONS`, `stale_reader`).
- **Text cleanup** (`opencrawl/textfix.py`): every record's title, text and markdown, new or already stored, has
  HTML entities decoded (never into markup), UTF-8 mis-read as Windows-1252 repaired, soft hyphens and zero-width
  characters dropped. E-mail-style dates (`Tue, 27 Oct 2026 15:05:21 -0500`) become ISO 8601.
- **Names and addresses** (`opencrawl/personname.py`): `plausible_person` tells a person's name from a page phrase;
  `clean_email` drops link leftovers and placeholder addresses (with `home_state`, another U.S. state's government
  domain). The records-contact finder uses it.

### Changed
- **robots.txt is read exactly as RFC 9309 says** (`opencrawl/polite.py` `Robots`), replacing Python's
  `urllib.robotparser`: the longest matching rule decides (Allow wins a tie), `*` and `$` work, blank lines do not end a
  group, our own group is found by product token, rules and addresses are compared percent-encoding-insensitively, a
  byte-order mark is not part of the first line. A 401/403/404 robots.txt means *no rules* (1.0 treated 401/403 as
  "disallow everything"); a 429, 5xx or dropped connection is a two-minute hold, then asked again, with one more try
  for a dropped connection. A bot-protection challenge in place of robots.txt is still a refusal. `Disallowed` now
  says why (unreachable, robots.txt failed, or the rule).
- **Block list**: Cloudflare's bare `error code: 10xx` refusals and Imperva's challenge served as a 200 page are
  recognized; a challenge inside an Internet Archive copy is the copied site's, never a refusal by the Archive; an
  entry can carry its own `ttl_days`.
- **Rate limiting**: slow responses are compared like with like (pages, documents, each API endpoint), a slow but
  successful answer still teaches the baseline, and `http.after_answer` spaces hosts from the end of an answer.
  `http.host_retries` sets retries after 429/503 per host (`web.archive.org: 0` by default).
- User-Agent default `OpenCrawl/1.1`.

### Fixed
- `tests/test_boarddocs.py` depended on the day it ran (a meeting from October 2026 stopped counting as recent).

### Upgrading from 1.0
Nothing to migrate: the database schema is unchanged, and rows stored by 1.0 are read with the same text cleanup new
rows get. Add the `archive:` section and the `web.archive.org` lines under `http:` from `config/settings.yaml` to your
project's settings (the defaults apply without them), and an empty `config/purge.yaml` if you want one.

## 1.0.0 (2026-11-06)

First release.
