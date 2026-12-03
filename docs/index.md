# OpenCrawl documentation

OpenCrawl is a polite, resumable crawler for **any list of websites, organizations or causes**. Give it the things
you want to cover; it finds where their records live, picks the cheapest way to read each (API, feed, sitemap, HTML,
headless browser), crawls inside a time budget, keeps everything in one SQLite database with full-text search, and
exports a JSON bundle a website or a spreadsheet can take as it is. It runs on a laptop, a server or a GitHub Actions
schedule, and nothing in it is tied to one place, one organization or one person.

Version 1.1 ([what changed](../CHANGELOG.md)).

## Start here

| | |
|---|---|
| [README](../README.md) | What's in it, quick start, configuration, sourcing rules, scheduling and cost, secrets |
| [Extending](extending.md) | Adapters for structured systems, derivers, page extractors, seed inspectors; `opencrawl probe` |
| [Civic module](civic.md) | Governments: registry, meeting portals, votes, elections, ballot questions, public records requests |
| [Research module](research.md) | Subjects tracked by name, graded evidence, quarantine, profiles |
| [Refusing sites and the Internet Archive](archive.md) | What is read when a site refuses the crawler, and how politely |
| [Security](../SECURITY.md) · [Privacy](../PRIVACY.md) | Threats and defenses; what is collected, kept, exported and erased |

## Five minutes

```bash
pip install "opencrawl[all] @ git+https://github.com/<you>/OpenCrawl.git"
opencrawl init my-project && cd my-project
#   config/targets.yaml: what to cover; config/settings.yaml: set http.user_agent to your repository's address
opencrawl doctor
opencrawl seed --max-minutes 10
opencrawl run --max-minutes 20
opencrawl search "budget"
opencrawl export && opencrawl summary
```

## Commands at a glance

| Command | What it does |
|---|---|
| `init`, `doctor`, `status` | Create a project, check its settings, see where it stands |
| `seed`, `targets`, `discover` | Find websites, portals and feeds; list sources; pick each source's channel |
| `run`, `delta`, `merge` | Crawl what is due (optionally sharded across runners) and merge the results |
| `archive refused` | Read sources that refuse the crawler from the Internet Archive's existing copies |
| `derive`, `transcripts`, `sponsors` | Structured records from crawled pages, documents and videos |
| `search`, `export` | Full-text search; the JSON bundle |
| `summary`, `coverage` | A run in one Markdown page; is the data filling, and what shrank |
| `probe` | A site as the crawler (and a browser) sees it, for building adapters |
| `tasks`, `blocked` | What needs a person; hosts that refused the crawler |
| `ocr`, `capture`, `screens` | Screenshots, scans and PDFs to text; the screenshot inbox |
| `subjects`, `posts`, `quarantine`, `finance`, `profiles`, `packets` | Research module |
| `records` | Public records requests (civic module) |
| `purge`, `cache`, `vault`, `backfill` | Erasure, retention and removed sources; the page cache; encrypted archives; daytime backfill |

`opencrawl <command> --help` lists each command's options.

## Ground rules the code keeps

- robots.txt is obeyed (read as RFC 9309 says). No CAPTCHA or challenge is solved, no login, no paywall, and the
  crawler never disguises what it is: its User-Agent names the project and where to find it.
- A site that refuses the crawler is read only from copies the Internet Archive already holds; nothing is ever asked to
  be saved there.
- Every record cites an address the crawler actually opened. Unverified material stays in a quarantine, out of
  profiles and exports.
- No photos of people are collected. Contact addresses in the User-Agent and requests are project or role addresses,
  never personal ones, and only when you set one.
- Logs, summaries and coverage reports carry counts, not people: subjects are never named in them.
