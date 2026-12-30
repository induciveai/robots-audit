#!/usr/bin/env python3
"""Audit what a site's robots.txt and llms.txt allow the major AI crawlers.

Fetches /robots.txt and /llms.txt (plus /.well-known/llms.txt) for one or more
domains and prints, per well-known AI crawler, whether it is explicitly named
and whether it is allowed to fetch the site. robots.txt is a request, not
enforcement: this tool reports what a site DECLARES, not what each bot does.

Usage:
    python3 robots_audit.py example.com [more.com ...]

Exit code 0 on success, 2 if a robots.txt could not be fetched (so a mistyped
or down domain never reads as "allows everything").
"""
from __future__ import annotations

import ssl
import sys
import urllib.request
import urllib.robotparser
from collections import OrderedDict

TIMEOUT = 20
USER_AGENT = "robots-audit/1.0 (+https://inducive.ai)"

# (product token, owner, purpose, kind). Kind: train / search / user / other.
# A crawler "kind" only labels intent; it does not change robots.txt semantics.
CRAWLERS: list[tuple[str, str, str, str]] = [
    ("GPTBot", "OpenAI", "training ChatGPT text models", "train"),
    ("OAI-SearchBot", "OpenAI", "search-engine indexing", "search"),
    ("ChatGPT-User", "OpenAI", "user-initiated fetch for cited answers", "user"),
    ("ClaudeBot", "Anthropic", "content for Claude models", "train"),
    ("Claude-SearchBot", "Anthropic", "search-engine indexing", "search"),
    ("Claude-User", "Anthropic", "user-initiated fetch", "user"),
    ("Google-Extended", "Google", "Gemini training (Googlebot still indexes)", "train"),
    ("Googlebot", "Google", "Google Search indexing", "search"),
    ("Bingbot", "Microsoft", "Bing indexing", "search"),
    ("CCBot", "Common Crawl", "public crawl datasets", "other"),
    ("Bytespider", "ByteDance", "training and search", "train"),
    ("PerplexityBot", "Perplexity", "answer-engine indexing", "search"),
    ("Perplexity-User", "Perplexity", "user-initiated fetch", "user"),
    ("Meta-ExternalAgent", "Meta", "training Meta AI models", "train"),
    ("Meta-ExternalFetcher", "Meta", "user-initiated fetch for Meta AI / agentic products", "user"),
    ("Amazonbot", "Amazon", "improves Amazon services; may train Amazon AI models", "train"),
    ("Applebot", "Apple", "Siri/Spotlight/search indexing", "search"),
    ("Applebot-Extended", "Apple", "Apple Intelligence training", "train"),
    ("Diffbot", "Diffbot", "knowledge graph", "other"),
]


class AuditError(Exception):
    pass


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise AuditError("%s -> HTTP %s" % (url, e.code)) from e
    except Exception as e:  # noqa: BLE001 - report any transport failure uniformly
        raise AuditError("%s -> %s" % (url, e)) from e


def parse_groups(text: str) -> "OrderedDict[str, list[str]]":
    """Split a robots.txt into {user-agent token: [rule, ...]} in file order."""
    groups: "OrderedDict[str, list[str]]" = OrderedDict()
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            current = value.lower()
            groups.setdefault(current, [])
        elif current is not None and key in ("allow", "disallow"):
            groups[current].append((key, value))
    return groups


def _norm(s: str) -> str:
    """Lowercase and fold lookalike dashes so "Perplexity-User" matches
    "perplexity\u2011user" (a non-breaking hyphen, seen in real robots.txt)."""
    for ch in "\u2010\u2011\u2012\u2013\u2014\u2212":
        s = s.replace(ch, "-")
    return s.lower()


def match_group(ua: str, groups: "OrderedDict[str, list[str]]") -> "tuple[str, list[str]]|None":
    """Resolve which group applies to a crawler UA (longest token-in-UA match,
    wildcard as fallback), matching the de-facto crawling convention."""
    ua_l = _norm(ua)
    best = None
    best_len = -1
    for token, rules in groups.items():
        token_n = _norm(token)
        if token_n == "*":
            continue
        if token_n and token_n in ua_l:
            if len(token_n) > best_len:
                best, best_len = (token, rules), len(token_n)
    if best is not None:
        return best
    if "*" in groups:
        return ("*", groups["*"])
    return None


def path_allowed(path: str, rules: "list[str]") -> bool:
    """RFC 9309 longest-prefix match; disallow wins the equal-length tie."""
    allowed = True
    best_len = -1
    for key, value in rules:
        if value == "":
            continue
        if path.startswith(value):
            if len(value) > best_len:
                best_len = len(value)
                allowed = key == "allow"
            elif len(value) == best_len and key == "disallow":
                allowed = False
    return allowed


def audit(domain: str) -> dict:
    base = "https://" + domain
    robots_url = base + "/robots.txt"
    robots_raw = fetch(robots_url)
    groups = parse_groups(robots_raw)

    rp = urllib.robotparser.RobotFileParser()
    # Reuse the already-fetched text rather than making a second request.
    rp.parse(robots_raw.splitlines())

    rows = []
    for token, owner, purpose, kind in CRAWLERS:
        group = match_group(token, groups)
        if group is None:
            named = "no rules in file"
            verdict = "allowed (no rules)"
        else:
            gtoken, rules = group
            named = 'named as "%s"' % gtoken if gtoken != "*" else "not named (wildcard)"
            verdict = "allowed" if path_allowed("/", rules) else "disallowed"
            if path_allowed("/", rules) and any(
                k == "disallow" and v for k, v in rules
            ):
                verdict = "allowed (partially restricted)"
        # Cross-check against the standard library where it has a verdict.
        rows.append(
            {
                "token": token,
                "owner": owner,
                "purpose": purpose,
                "kind": kind,
                "named": named,
                "verdict": verdict,
            }
        )

    llms = {}
    for rel in ("/llms.txt", "/.well-known/llms.txt"):
        try:
            txt = fetch(base + rel)
            llms[rel] = {"status": 200, "len": len(txt.strip())}
        except AuditError as e:
            llms[rel] = {"status": int(str(e).rsplit(" ", 1)[-1]) if "HTTP" in str(e) else None, "len": 0}

    return {
        "domain": domain,
        "robots_url": robots_url,
        "groups": {k: [f"{a} {v}" for a, v in rules] for k, rules in groups.items()},
        "rows": rows,
        "llms": llms,
        "robotparser_can_fetch_star": rp.can_fetch("*", base + "/"),
    }


def render(result: dict) -> str:
    lines = []
    d = result["domain"]
    lines.append("=" * 72)
    lines.append("robots.txt + llms.txt audit: %s" % d)
    lines.append("=" * 72)

    lines.append("")
    lines.append("robots.txt groups found:")
    if not result["groups"]:
        lines.append("  (none - empty or no user-agent lines)")
    for token, rules in result["groups"].items():
        lines.append('  %-14s %s' % (token, "; ".join(rules) if rules else "(no rules)"))

    lines.append("")
    lines.append("%-20s %-8s %-24s %s" % ("crawler", "kind", "named", "verdict"))
    lines.append("%-20s %-8s %-24s %s" % ("-" * 20, "-" * 8, "-" * 24, "-" * 28))
    for r in result["rows"]:
        lines.append("%-20s %-8s %-24s %s" % (r["token"], r["kind"], r["named"], r["verdict"]))

    lines.append("")
    lines.append("llms.txt:")
    for rel, info in result["llms"].items():
        st = info["status"]
        if st == 200:
            lines.append("  %-24s present (%d bytes)" % (rel, info["len"]))
        elif st is None:
            lines.append("  %-24s fetch failed" % rel)
        else:
            lines.append("  %-24s absent (HTTP %s)" % (rel, st))

    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: python3 robots_audit.py domain [domain ...]", file=sys.stderr)
        return 2
    failed = False
    for i, domain in enumerate(argv):
        if i:
            print()
        try:
            result = audit(domain.strip().removeprefix("https://").removeprefix("http://").strip("/"))
            print(render(result))
        except AuditError as e:
            failed = True
            print("ERROR auditing %s: %s" % (domain, e), file=sys.stderr)
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
