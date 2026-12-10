#!/usr/bin/env python3
"""
Daily "anywhere" magnet hunter for hindi-webdl-site.

Purpose
-------
For DownloadHub new-title names that 1TamilVB does NOT cover, find a real
magnet link from anywhere on the open web (eztv.lol, 1331x.com, knaben.org,
rarbg, eztv, torbt, nyaa, ...). The 1TamilVB-matched titles are already
handled by the 6h GitHub Actions cron in `refresh.yml`; this script fills the
gap so every DownloadHub new title gets a real magnet.

How to run
----------
This script imports `hermes_tools`, which is only available inside a Hermes
agent environment. To run it, execute it through an agent `execute_code`
cell (which has `hermes_tools` pre-loaded in the kernel) or via a Hermes
cronjob with no_agent=False. A bare `python daily_web_fallback.py` from the
shell will fail with ModuleNotFoundError — that's expected.

If you must run it headless, set HERMES_PYTHON to point at the Hermes
python and put /Users/armaan/.hermes/hermes-agent on PYTHONPATH:
    PYTHONPATH=/Users/armaan/.hermes/hermes-agent python daily_web_fallback.py
(only works if `hermes_tools` is importable from that dir on your machine;
it is NOT a plain pip module, it's an internal Hermes package.)
"""
import json, re, sys, time, os
from urllib.parse import urlparse

# 1. Import hermes_tools (available in Hermes agent env; optional PYTHONPATH)
try:
    from hermes_tools import web_search, terminal
except ModuleNotFoundError:
    _hp = "/Users/armaan/.hermes/hermes-agent"
    if _hp not in sys.path:
        sys.path.insert(0, _hp)
    try:
        from hermes_tools import web_search, terminal
    except Exception:
        print("FATAL: hermes_tools not importable. Run this script via a Hermes "
              "agent (execute_code or cronjob with no_agent=False), not bare shell.",
              file=sys.stderr)
        sys.exit(2)

# 2. Import the repo's pipeline
SITE = os.environ.get("HINDI_WEBDL_SITE", "/Users/armaan/kodi-tamilmv/hindi-webdl-site")
if SITE not in sys.path:
    sys.path.insert(0, SITE)
import build_hindi_feed as B

FEED = os.path.join(SITE, "feed.json")
PAGE = os.path.join(SITE, "index.html")


def hunt(name, year=""):
    """Find a real magnet for `name` via Hermes web_search + trusted torrent hosts."""
    q = f"{name} {year} web-dl magnet".strip()
    r = web_search(q, limit=10)
    hits = r.get("data", {}).get("web", [])
    for h in hits:
        u = h.get("url", "")
        blob = (u + h.get("title", "") + h.get("description", "")).lower()
        host_ok = any(a in u.lower() for a in B.WEB_HOST_ALLOW)
        if not (host_ok or "magnet" in blob or "btih" in blob):
            continue
        try:
            page = B.requests.get(u, headers=B.UA, timeout=15, allow_redirects=True).text
        except Exception:
            continue
        mags = B.MAGNET_FULL.findall(page)
        if mags:
            best = max(mags, key=len)
            print(f"  [cron] {name} -> magnet from {urlparse(u).netloc}", file=sys.stderr)
            return {"magnet": best, "from": urlparse(u).netloc, "url": u}
    return None


def main():
    # Base build: 60 main titles + 15 DownloadHub titles matched on 1TamilVB
    t1 = terminal(
        f"cd {SITE} && python build_hindi_feed.py --limit 60 --dh-limit 15 "
        f"--web-limit 0 --json feed.json --html index.html"
    )
    base_total = 0
    m = re.search(r"(\d+) titles", t1.get("output", ""))
    if m:
        base_total = int(m.group(1))
    print(f"  [cron] base feed: {base_total} titles", file=sys.stderr)

    feed = json.load(open(FEED))
    already = {m_["title"].lower() for m_ in feed
               if m_.get("watchlist") in ("DownloadHub", "DownloadHub (web fallback)")}

    # Hunt for DownloadHub titles 1TamilVB didn't cover
    dh = B.downloadhub_watchlist(60)
    added = []
    for d in dh:
        if len(added) >= 15:
            break
        if d["title"].lower() in already:
            continue
        r = hunt(d["title"], d.get("year", ""))
        if not r:
            continue
        toks, year = B._slug_tokens(d["slug"])
        res = "2160p" if re.search(r"2160p|4k|uhd", d["slug"], re.I) else "1080p"
        feed.append({
            "title": d["title"],
            "year": d.get("year") or year,
            "source": "Web",
            "quality": "Web-DL",
            "res": res,
            "langs": ["hindi"] if d.get("category") in ("bollywood-movies", "hindi-tv-shows") else [],
            "magnets": [r["magnet"]],
            "topic_url": r["url"],
            "web_from": r["from"],
            "poster": B.placeholder(d["title"]),
            "watchlist": "DownloadHub (web fallback)",
            "updated": time.strftime("%Y-%m-%d"),
        })
        already.add(d["title"].lower())
        added.append((d["title"], r["from"]))
        time.sleep(0.4)

    # Persist + regenerate page
    with open(FEED, "w") as f:
        json.dump(feed, f, indent=2)
    B.write_github_page(feed, PAGE)

    # Commit + push + dispatch workflow (only if new titles)
    if added:
        t2 = terminal(
            f"cd {SITE} && git add feed.json index.html && "
            f"git commit -m 'daily web-fallback: +{len(added)} magnets from open web' -q && "
            f"git push origin main -q 2>&1 | tail -3"
        )
        pat = open("/Users/armaan/Documents/zainrash.txt").read().strip()
        t3 = terminal(
            f"curl -s -X POST "
            f"-H 'Authorization: token {pat}' "
            f"-H 'Accept: application/vnd.github.v3+json' "
            f"https://api.github.com/repos/armaan83/kodi-tamilmv/actions/workflows/refresh.yml/dispatches"
        )
        print(f"  [cron] pushed; dispatch: {t3.get('output','')[:80]}", file=sys.stderr)

    # Final summary (stdout is what the cron delivers)
    print(f"added={len(added)} total_feed={len(feed)}")
    if added:
        for title, host in added:
            print(f"  + {title} ({host})")
    else:
        print("no new titles today (all DownloadHub names already in feed)")


if __name__ == "__main__":
    main()
