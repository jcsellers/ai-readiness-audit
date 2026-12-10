Check whether AI search can find, read and cite a website. For each site you
give, it reports which AI crawlers its robots.txt lets in (ChatGPT, Claude,
Perplexity, Google, Bing and the training bots), checks its `llms.txt` and
sitemap, reads the home page the way AI crawlers do (without JavaScript), and
gives a **0-100 score with the fixes in order of importance**.

> **Try it free:** press **Start**: the example input returns real results in
> under 10 seconds. Apify's free plan ($5 of usage a month) covers about
> **1,000 website audits** a month with this Actor, and anything that fails or
> is refused is never charged.

> **Compliance-friendly by design.** It reads only what each site's robots.txt
> lets any bot read, under its own name: no proxies, no logins, no CAPTCHA
> solving, no stealth. It never pretends to be GPTBot or any other crawler:
> what each AI crawler may do comes from the site's own robots.txt.

## Why this one

- **AI search and AI training, kept apart.** Blocking `GPTBot` (training) is a
  policy choice; blocking `OAI-SearchBot` (ChatGPT search) keeps you out of
  ChatGPT's answers. The score counts only what affects being found and cited,
  and says which is which.
- **20 AI crawlers, by their documented names**, each with allowed or blocked
  for your home page, plus every user-agent your robots.txt names.
- **The JavaScript trap.** Most AI crawlers do not run JavaScript. If your
  home page is an empty app shell until scripts run, you are invisible to them,
  and this says so.
- **llms.txt checked against the llmstxt.org format**, not just found: title,
  summary, sections and links.
- **Fixes, not just findings.** Every issue comes with severity and the fix.
- **Cheap enough for a whole client list:** $5 per 1,000 sites. Sites it could
  not read are free.

## Quick start

1. Paste domains into **Websites**, one per line.
2. Run. Each site becomes one row: score, grade, crawler access, issues.
3. Sort by score, or filter on `ai_search_access` = `blocked`, to see who needs help first.

## Who uses it

- **SEO and marketing agencies** auditing clients and prospects for AI search (GEO/AEO).
- **Site owners** checking that a CDN or plugin did not block AI search bots.
- **AI agents** asked "can ChatGPT see this site?", via MCP.
- **Researchers** tracking which sites block AI crawlers.

## What it checks

### AI crawlers in robots.txt

Search and answer crawlers (blocking them lowers the score):
`OAI-SearchBot`, `ChatGPT-User`, `Claude-SearchBot`, `Claude-User`,
`PerplexityBot`, `Perplexity-User`, `DuckAssistBot`, `MistralAI-User`,
`Googlebot`, `Bingbot`.

Training crawlers (reported, never scored): `GPTBot`, `ClaudeBot`,
`anthropic-ai`, `Google-Extended`, `Applebot-Extended`, `CCBot`,
`Meta-ExternalAgent`, `Bytespider`, `Amazonbot`,
`cohere-training-data-crawler`.

Each crawler gets the answer RFC 9309 gives its name for your home page: its
own group in robots.txt if there is one, otherwise the `*` group.

### The score

| Check | Points |
|---|---|
| AI search crawlers may read the home page (half if some are blocked) | 25 |
| The content is in the HTML, not built by JavaScript | 15 |
| No `noindex` (meta robots or `X-Robots-Tag`) | 10 |
| schema.org JSON-LD (10), with an Organization or WebSite (5) | 15 |
| `llms.txt` found (6) and well formed (4) | 10 |
| Sitemap found (6), listed in robots.txt (2), updated within a year (2) | 10 |
| Title (5) and meta description (5) of useful length | 10 |
| Canonical link (3) and `lang` (2) | 5 |

Grades: A 90+, B 75+, C 60+, D 40+, F below.

## Output

One row per website:

| field | example |
|---|---|
| `score`, `grade` | `72`, `C` |
| `ai_search_access` | `open`, `partly_blocked` or `blocked` |
| `ai_training_access` | `partly_blocked` |
| `ai_crawlers` | `{"GPTBot": "blocked", "OAI-SearchBot": "allowed", ...}` |
| `blocked_crawlers` | `["GPTBot", "CCBot"]` |
| `named_in_robots_txt` | every user-agent your robots.txt gives its own rules |
| `llms_txt` | `{"found": true, "valid": false, "links": 12, "problems": ["no summary blockquote ..."]}` |
| `sitemap` | `{"found": true, "entries": 840, "newest_lastmod": "2026-11-30", "problems": []}` |
| `title`, `meta_description`, `canonical`, `language`, `h1_count` | the page's tags |
| `schema_types` | `["Organization", "WebSite", "Product"]` |
| `text_chars`, `needs_javascript` | `5210`, `false` |
| `noindex`, `noai_meta` | `false`, `false` |
| `issues` | `[{"severity": "high", "code": "needs_javascript", "message": "...", "fix": "..."}]` |
| `status`, `reason` | `ok`, or why the site was not audited |

The **SUMMARY** record lists every site's status and score, and how many were
charged.

## Pricing

| Event | Price |
|---|---|
| Website audited | **$5 per 1,000 websites** ($0.005 each) |

**Never charged:** sites that refuse bots (401/403 or a bot challenge),
sites whose robots.txt closes the home page to bots (their AI crawler rules are
still shown, free), missing or failing sites, duplicates, and sites not reached
before your time or spending limit.

## Use it from Claude, Cursor or any MCP client

Add Apify's MCP server with this Actor as a tool:

```
https://mcp.apify.com/?tools=fabricable_steel/ai-readiness-audit
```

Then ask: *"Run an AI readiness audit on example.com and tell me the top three fixes."*

## For AI agents

- Input: `{"websites": ["example.com"]}`. Output: one row per site.
- `score` and `issues` (sorted by severity, each with a `fix`) answer most questions.
- `ai_search_access` answers "can AI search engines see this site?";
  `ai_training_access` answers "does this site opt out of AI training?".
- A row with `status` other than `ok` was not charged; `reason` says why.

## How it reads sites, and what it will not do

Per site, at most four requests: robots.txt, the home page, `/llms.txt` and
one sitemap file, each only if robots.txt allows any bot to read it, one
second apart. A 401 or 403, or a bot challenge, ends that site for the run and
is never retried. It does not run JavaScript, follow links, crawl other pages,
or send requests under any name but its own (`AIReadinessAudit`).

## Data access policy

- **Identity:** every request says who we are; no proxies, no rotating
  identities, no cookies, no logins.
- **Permission:** robots.txt is read first; only rules for all bots (`*`) or
  our own name apply to us. A site that allows Googlebot but not others is
  closed to us.
- **Refusals:** a 401/403 or a bot challenge is final for the run, reported
  as `blocked`, and free.
- **Data:** robots.txt, llms.txt, sitemaps and page tags are what a site
  publishes for machines. No personal data is collected.

## Works well with

- [Sitemap Scraper](https://apify.com/fabricable_steel/sitemap-extractor): every URL the site publishes, with a status check for each.
- [Tech Stack Detector](https://apify.com/fabricable_steel/tech-stack-detector): the platform and tools behind each site.
- [Website Screenshots](https://apify.com/fabricable_steel/website-screenshot): a picture of the page that browsers and AI agents see.

All of them follow the same rules: robots.txt respected, our own name on every request, and you pay only for results.

## FAQ

**Why does a site I can open show `blocked`?** Its firewall refused an honest
bot. We do not get around that; the row is free.

**Should I unblock GPTBot?** That is a training decision for you. To appear in
ChatGPT answers, what matters is `OAI-SearchBot` and `ChatGPT-User`.

**Is llms.txt required?** No search engine requires it yet; it is a cheap,
low-risk way to point assistants at your best pages, so it carries 10 points.

**Does it check Cloudflare's AI bot blocking?** Only what robots.txt says. A
firewall rule that blocks AI crawlers by name cannot be seen without sending
requests under their names, which we do not do.
