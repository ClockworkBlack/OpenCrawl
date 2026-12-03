# Sites that refuse the crawler: the Internet Archive's copies

Some public sites answer an automated reader with a 403, a bot-protection challenge (Cloudflare, Imperva, Akamai,
DataDome...) or a robots.txt `Disallow`. OpenCrawl never works around that: it does not solve challenges, rotate
addresses, borrow a browser's cookies, log in, or present itself as anything but itself.

What the Internet Archive already holds of such a site is public, though, and may be read. `opencrawl archive refused`
does that, after each crawl in the GitHub Actions workflow.

## What it reads

1. **Which sources.** Those whose last run in `state/progress.json` was refused: `blocked: ...` (a challenge or a
   refused front page) or `stopped: robots.txt disallows ...`. Not a source that was merely unreachable (a timeout,
   no such host), and never one closed by a login or a paywall (401, 402): those are not public pages.
2. **Which pages.** The Archive's capture index (CDX, a documented public API) is asked for the source's pages and
   PDFs captured within `archive.recent_days` (two years). The newest capture of each address is kept; the source's
   own `include` / `exclude` rules apply; images, scripts, feeds, search and login pages are skipped. Pages whose
   address matches the hot-link words (agendas, minutes, ordinances, council...) come first, then PDFs, then the newest.
3. **How many.** At most `archive.pages_per_source` (40) per source and `archive.max_sources` (10) sources per run;
   each source again after `archive.recheck_days` (30). Never-read sources first, then by tier.
4. **What is kept.** A page becomes a record of the source's own kind, a PDF a `document` (so the derivers read
   it). `url` is the Archive's copy (`https://web.archive.org/web/<timestamp>/<address>`), `meta.original` the
   site's address, `meta.captured` the capture day, `channel` "archive", `meta.via` "wayback". A capture that is the
   site's challenge page (many firewalls turn the Archive's own crawler away too) is counted and passed over.

## How politely

- One request every 4 seconds to web.archive.org (`http.host_intervals`); the capture index allows about 24 a minute.
- No retry after a 429 (`http.host_retries: {web.archive.org: 0}`): the Archive blocks an address for an hour when it
  keeps asking after one. The first 429, 5xx, refusal or robots.txt disallow switches the archive off for the rest of
  the run; the source being read is not stamped, so the next run carries on with it.
- The archived pages are pages: read only where web.archive.org's robots.txt allows.
- Never **Save Page Now**: that would have the Archive fetch the refusing site on the crawler's behalf, which is a way
  around the refusal, not a reading of what was already public.

## Settings

```yaml
# config/settings.yaml
archive:
  refused_sources: true        # false: never read refused sources from the archive
  max_sources: 10
  pages_per_source: 40
  recent_days: 730
  recheck_days: 30
http:
  host_intervals: {web.archive.org: 4}
  host_retries: {web.archive.org: 0}
  api_endpoints: [web.archive.org/cdx/search/cdx]
```

On GitHub Actions, the repository variable `ARCHIVE_MINUTES` (default 10) caps the step; `0` switches it off.

## For anything newer

The Archive's copies can be months old. For current records: ask the site's operator to allow the crawler's
User-Agent at its crawl rate, or to publish a feed; or, for a government, make a public records request
(`opencrawl records`, civic module). `opencrawl tasks` lists what needs a person.

## In code

`opencrawl/wayback.py` (`Wayback`) is the shared reader: the capture index, a page as captured (without the Archive's
banner), the last capture of a site that still passes a check you give (`last_good`: for a domain that lapsed or
changed hands), a site's pages as captured on or before a day (`site_pages`), and the newest capture of an article that
is gone (`article`). `opencrawl/archive_sources.py` uses it for refused sources.
