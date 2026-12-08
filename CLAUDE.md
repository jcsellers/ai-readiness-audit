# CLAUDE.md — ai-readiness-audit

An Apify actor that audits websites for AI search: what each site's robots.txt
tells 20 AI crawlers, its llms.txt and sitemap, and the home page as AI
crawlers read it (no JavaScript), with a 0-100 score and fixes. Sold by
pay-per-event. Built from the same template as `jcsellers/website-contacts`
and its siblings; a fix to shared scaffolding (CI, alert action, store test,
smoke pattern, `http.py`) usually belongs in all of them. Low-touch is the
point: everything that can break should tell us, and nothing should need a
human to keep running.

## The rule that is not negotiable

**Read what a site lets any bot read, as ourselves, and stop when it says
no.** This is the StoreWatch Tools access rule, changed by the owner on
2026-11-26 from "only what a site serves to any visitor, plain requests only".

- **Web pages:** robots.txt is asked first, and only the rules for
  `User-agent: *` (or our own name) count. A site that allows Googlebot but
  not everyone is closed to us.
- **APIs and feeds published for programs** (Apple's lookup API, job-board
  embed APIs, RDAP, DNS-over-HTTPS) are used as documented, within their
  published limits.
- **Official APIs that need a key** are allowed only with a key the buyer
  brings, under the buyer's own agreement with that platform. We never lend
  our own account or key.
- **As ourselves:** an honest User-Agent that names us. No proxies, no
  rotating identities, no cookies or logins, no CAPTCHA solving, no stealth
  or fingerprint evasion.
- **No means no:** a 401/403, a bot challenge (Cloudflare, DataDome and the
  like) or a robots.txt disallow ends that site for the run. It is reported
  (`blocked`, `disallowed_by_robots`) and unbilled, and never retried with a
  different identity.
- **A headless browser is allowed** to render pages robots.txt allows, as a
  plain browser that says what it is. Never to get past a refusal.
- **Read the terms before building around one site.** If a site's terms
  forbid automated access, we do not build for it, whatever robots.txt says.
- **Business data, not people.** No profiles of people and no personal
  contact details collected in bulk. Contacts a company publishes for itself
  (info@, a sales line, its social accounts) are business data.

The 2025 Google and Reddit suits against scraping vendors were brought over
circumventing blocks and hiding identities, and the owner is a federal
employee. A feature that needs any of the banned things is a feature we do
not build, and a refusal shown as `blocked` is the correct outcome, not a bug
to engineer around.

**This actor** reads, per site, robots.txt and then only what it lets any
bot read: the home page, `/llms.txt` and one sitemap file, one second apart.
**What an AI crawler may do is read from the site's robots.txt alone** (Protego
with that crawler's token). Never send a request under another crawler's name
to see how a firewall treats it: that is a disguised identity, and
`test_we_never_send_another_crawlers_name` pins it. Sitemaps are parsed with
defusedxml: they are untrusted input.

`tests/test_policy.py` pins how this actor keeps the rule: only `http.py`
sends requests, robots.txt is asked before the home page, llms.txt and the
sitemap, cookies are refused. Change a pin only together with the feature that
needs it, never to make a test pass.

## Billing rules (README promises them to buyers; change both together)

- `site`: one per website row delivered with status `ok` (home page read and audited).
- Never billed: any other status (their AI crawler rules are still delivered
  when robots.txt could be read), duplicates (`www.` included), websites not
  reached before the time or spending limit. All pinned in `tests/test_run.py`.

## The score

`score.py` holds the weights (they add to 100, pinned in `tests/test_checks.py`
and listed in the README, pinned in `tests/test_schema.py`). Blocking training
crawlers is never scored: it is the site's policy choice. Crawler tokens live in
`crawlers.py`; when a company documents a new one, add it there and to the README.

## Shared code

The run deadline and the other modules every actor shares (memory store,
collapse guard, batched delivery, the access-rule client pieces, per-site
pacing) live in `jcsellers/storewatch-core`, pinned in `pyproject.toml` to a
release commit's archive. Fix them there, with a test, and move actors to the
new commit with its `scripts/bump.py`; never copy one back in. Shared setup
files (CI, dependency audit, Dependabot, pre-commit) come from its `template/`;
its `scripts/sync_template.py` reports drift. Files this repo keeps as its own
are listed in `.template-keep`.

## Before you push

Run `make verify`. CI runs exactly that: pre-commit hooks, strict pyright on
`src/`, a 90% coverage floor, and `make smoke`, which runs the real Apify entry
point on local storage.

## Layout

- `http.py`: the only code that sends requests; the access policy and robots.txt.
- `crawlers.py`: AI crawler tokens and their answers from robots.txt.
- `page.py`: home page HTML -> tags, JSON-LD types, text without JavaScript.
- `files.py`: llms.txt and sitemap checks.
- `score.py`: weights, grade and issues with fixes.
- `run.py`: orchestration and billing, platform-free and fully tested.
- `main.py`: thin Apify SDK wiring, plus the polite per-site pacing.

## Things a human reads: render them

The status message, the SUMMARY record and the README are what buyers and
their AI agents read. After changing any of them, run `make smoke` and read the
output, not just the assertions.
