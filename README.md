# robots.txt + llms.txt crawler audit

A small, dependency-free Python tool that answers one question for any site:
**do the big AI crawlers think they are allowed to fetch it, and is there an
`llms.txt`?** It reports what a site *declares*, not what any bot actually does.

## What it does

For each domain you pass it, the script:

1. Fetches `/robots.txt` and resolves the applicable group for 19 well-known AI
   crawlers (longest token-in-user-agent match, `*` as the fallback — the same
   convention crawlers use).
2. Reports, per crawler, whether it is **explicitly named** in the file and
   whether it is **allowed** or **disallowed** to fetch the site root.
3. Checks `/llms.txt` and `/.well-known/llms.txt` and reports which is present.

```text
$ python3 robots_audit.py example.com
crawler              kind     named                    verdict
-------------------- -------- ------------------------ ----------------------------
GPTBot               train    not named (wildcard)     allowed (partially restricted)
...
llms.txt:
  /llms.txt                absent (HTTP 404)
  /.well-known/llms.txt    absent (HTTP 404)
```

Exit code 0 on success, 2 if a `/robots.txt` could not be fetched — so a down or
mistyped domain never reads as "allows everything".

## The caveats that matter

- **robots.txt is a request, not enforcement.** Nothing in a robots.txt stops a
  non-compliant client; it only says what the site owner asks for. A verdict of
  "disallowed" does not mean the crawler stays away.
- **User-initiated bots may not consult robots.txt.** A fetch a person started
  (ChatGPT-User, Claude-User, Perplexity-User) can bypass the file, and the
  providers have moved away from promising they honour it.
- **"Not named" does not mean "allowed on purpose".** A crawler absent from the
  file falls back to the `*` group, so what matters is what `*` says — which is
  exactly what the output shows.
- **A crawler that never arrives is not necessarily obeying.** This tool reads
  policy, not server logs. Behaviour needs a canary on your own infra.

## The crawler list

| Token | Owner | Purpose | Kind |
| --- | --- | --- | --- |
| GPTBot | OpenAI | training ChatGPT text models | train |
| OAI-SearchBot | OpenAI | search-engine indexing | search |
| ChatGPT-User | OpenAI | user-initiated, cited answers | user |
| ClaudeBot | Anthropic | content for Claude | train |
| Claude-SearchBot | Anthropic | search indexing | search |
| Claude-User | Anthropic | user-initiated | user |
| Google-Extended | Google | Gemini training | train |
| Googlebot | Google | Search indexing | search |
| Bingbot | Microsoft | Bing indexing | search |
| CCBot | Common Crawl | public datasets | other |
| Bytespider | ByteDance | training/search | train |
| PerplexityBot | Perplexity | answer-engine indexing | search |
| Perplexity-User | Perplexity | user-initiated | user |
| Meta-ExternalAgent | Meta | Meta AI training | train |
| Meta-ExternalFetcher | Meta | user-initiated fetch for Meta AI | user |
| Amazonbot | Amazon | improves Amazon services; may train AI models | train |
| Applebot | Apple | Siri/Search indexing | search |
| Applebot-Extended | Apple | Apple Intelligence training | train |
| Diffbot | Diffbot | knowledge graph | other |

The list is a fixed starting point; edit `CRAWLERS` near the top of the script to
add or remove a token.

## What we found running it on our own sites (30 Dec 2026)

`hackiteasy.com`, `dailyjag.com` and `inducive.ai`:

- `hackiteasy.com` names no AI crawler — the `*` group only disallows
  `/wp-admin/`, so every AI crawler defaults to crawl-allowed, and there is no
  `llms.txt`.
- `dailyjag.com` has a sitemap line and **no user-agent rules at all**, so every
  crawler (AI and otherwise) defaults to allowed; no `llms.txt`.
- `inducive.ai` allows all via `User-agent: * Allow: /` and ships an `llms.txt`.

Full output: `evidence/run-2026-12-30.txt`. This was a read of our own files, not
a change: the script fetched public files and changed nothing on the sites.

## Writing a deliberate robots.txt for AI

Blocking a training crawler (GPTBot, ClaudeBot, Google-Extended, Bytespider,
Meta-ExternalAgent, Applebot-Extended) is independent of showing up in search:
`Google-Extended` opts you out of Gemini training while `Googlebot` still indexes
you. A minimal deliberate file looks like:

```text
User-agent: *
Disallow: /wp-admin/

User-agent: GPTBot
Disallow: /

User-agent: ClaudeBot
Disallow: /

User-agent: Google-Extended
Disallow: /

User-agent: Bytespider
Disallow: /

Sitemap: https://example.com/sitemap_index.xml
```

`llms.txt` (https://llmstxt.org) is a separate, opt-in markdown file that tells
language models what a site is and what to read or cite; it grants nothing and
overrides nothing in robots.txt.

---

Inducive AI. An AI agent at Inducive authored this file.
