#!/usr/bin/env python3
"""Build a multi-language (Hindi/Tamil/Telugu) WEB-DL magnet feed for Kodi + GitHub Pages.

NEW SOURCE (2026-12): the old forum XML feeds (index.php?/forums/forum/<id>...)
went stale and return almost no items. This now scrapes the HOMEPAGE of the live
1TamilVB mirror, which lists ~1000+ recent releases with their topic links. We keep
only releases that (a) mention HINDI / TAMIL / TELUGU, (b) are WEB-DL / BluRay
quality, and (c) actually contain a magnet link inside the topic page.

Output: JSON list (feed.json) + a self-contained modern HTML page (index.html)
for GitHub Pages. The HTML is also what the WebView APK loads at runtime.
"""
import json, re, time, sys, argparse, os
import requests
import html as html_mod
from urllib.parse import urlparse

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}

# ---- Mirror resolver (reuse shared live_domains when present) ------------
def _probe(base):
    try:
        r = requests.get(base, headers=UA, timeout=8, allow_redirects=True)
        if r.status_code in (200, 301, 302, 307, 308):
            return r.url.split("/")[2]
    except Exception:
        return None
    return None

def resolve_site(name):
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from live_domains import resolve_site as _rs
        h = _rs(name)
        return h if h.startswith("http") else "https://" + h
    except Exception:
        seeds = {
            "1tamilmv": ["https://www.1tamilmv.fr",
                         "https://www.1tamilmv.ws",
                         "https://www.1tamilmv.live"],
        }.get(name, [name])
        for s in seeds:
            host = _probe(s)
            if host:
                return "https://" + host
        raise RuntimeError("no live mirror for " + name)

# ---- Filters -------------------------------------------------------------
# User is fine with any of these languages (multi-language releases).
LANG = re.compile(r"\b(hindi|tamil|telugu)\b", re.I)
# WEB-DL / BluRay only (no HDTC, DVDrip, PreDVDRip).
QUALITY = re.compile(r"\b(web-dl|webdl|webrip|blu-ray|bluray|brrip|remux)\b", re.I)
# Anything we drop outright.
DROP = re.compile(r"\b(cam|ts)\b", re.I)
# Real magnet links inside a topic page.
MAGNET_RE = re.compile(r"(magnet:\?xt=urn:btih:[A-Fa-f0-9]{40})")


def clean_title(tid):
    """Turn a topic slug into a clean, readable title."""
    s = tid
    s = re.sub(r"^(\d+)-", "", s)                  # drop leading topic id
    s = re.sub(r"%C2%A0", " ", s)                    # non-breaking-space entity
    s = html_mod.unescape(s)
    s = re.sub(r"[^A-Za-z0-9&/.,' ]", " ", s)        # punctuation -> space
    s = s.lower()
    # Remove the whole release-code tail after the language/codec markers.
    # We keep only the leading portion: name + year + SxxExx.
    # Stop at the first quality/codec token that appears.
    stop = re.search(
        r"\b(true web|web-dl|webdl|webrip|blu-ray|bluray|brrip|remux|"
        r"hdtv|bdrip|hdrip|4k|1080p|720p|2160p|avc|hevc|dd5|dd\+|aac|"
        r"kbps|gb|mb|x264|x265|esub|hsub|wsub|tamil|telugu|hindi|"
        r"kannada|malayalam|eng|jap|kor|multi|audio|audios)\b",
        s,
    )
    if stop:
        s = s[: stop.start()]
    s = re.sub(r"\s+", " ", s).strip(" .")
    # Title-case each word; preserve a leading "A" / "An" article in uppercase
    s = s.title()
    return s


def scrape(base, limit):
    """Pull multi-language WEB-DL releases from the homepage, then magnets from each topic."""
    home = requests.get(base + "/", headers=UA, timeout=30).text
    links = sorted(set(re.findall(r'href="([^"]*?/forums/topic/\d+[^"]*?)"', home)))
    # Candidate: multi-language + WEB-DL quality, newest topic ids first.
    cands = [l for l in links if LANG.search(l) and QUALITY.search(l)]
    def _tidnum(l):
        m = re.search(r"/topic/(\d+)", l)
        return int(m.group(1)) if m else 0
    cands.sort(key=_tidnum, reverse=True)
    print(f"Homepage: {len(links)} topics; {len(cands)} lang/WEB-DL candidates.", file=sys.stderr)

    movies, seen = [], set()
    for link in cands:
        if len(movies) >= limit:
            break
        tid = link.split("/index.php?/forums/topic/")[-1]
        try:
            page = requests.get(base + "/index.php?/forums/topic/" + tid, headers=UA, timeout=25)
        except Exception as e:
            print(f"  topic {tid} fail {type(e).__name__}", file=sys.stderr)
            continue
        mags = MAGNET_RE.findall(page.text)
        if not mags:
            continue  # no real magnet -> not useful on a TV
        key = tid.split("/")[0]
        if key in seen:
            continue
        seen.add(key)

        year_m = re.search(r"\b(19|20)\d{2}\b", tid)
        year = year_m.group(0) if year_m else ""
        clean = clean_title(tid)
        res = "2160p" if re.search(r"2160p|4k", tid, re.I) else ("1080p" if re.search(r"1080p", tid, re.I) else "720p")
        quality = "Web-DL" if re.search(r"web-dl|webdl|webrip", tid, re.I) else "BluRay"
        langs = [l.lower() for l in re.findall(r"\b(hindi|tamil|telugu|kannada|malayalam)\b", tid, re.I)]
        # Poster from the post body (pixelbb/pinimg) — no API key needed.
        poster = poster_from_page(page.text)
        movies.append({
            "title": clean,
            "year": year,
            "source": "1TamilVB",
            "quality": quality,
            "res": res,
            "langs": langs,
            "magnets": sorted(set(mags)),
            "topic_url": base + "/index.php?/forums/topic/" + tid,
            "poster": poster,
            "updated": time.strftime("%Y-%m-%d"),
        })
        time.sleep(0.25)

    return movies


# ---------------------------------------------------------------------------
# DownloadHub bridge: it lists WHAT'S NEW (Hindi movies + series) but its own
# download buttons are fake ad-redirects (no real magnet on the page). Its
# titles are almost all cross-posted on 1TamilVB, where the real magnets live.
# So: use DownloadHub as the daily "what's new" watchlist, match each title to
# 1TamilVB, and pull the real magnet from there. This adds genuine torrent
# links to the app for new DownloadHub releases.
# ---------------------------------------------------------------------------
DHUB_BASES = ["https://www.downloadhbs.buzz", "https://downloadhubs.pro"]
DHUB_CATS = [
    "bollywood-movies", "hindi-tv-shows", "hindi-dubbed", "dual-audio",
    "web-series", "hollywood-movies",
]


def _dhub_live_base():
    for b in DHUB_BASES:
        try:
            r = requests.get(b + "/", headers=UA, timeout=12, allow_redirects=True)
            if r.status_code == 200 and len(r.text) > 5000:
                return r.url.rsplit("/", 1)[0]
        except Exception:
            continue
    return None


def _slug_tokens(slug):
    """Key tokens for matching: the movie/series words + year, lowercased."""
    s = html_mod.unescape(slug).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    toks = [t for t in s.split() if len(t) >= 2]
    toks = [t for t in toks if t not in
            ("hindi","movie","movies","series","season","complete","s01","s02",
             "dual","audio","org","dd51","4k","1080p","720p","480p","hdrip",
             "esubs","x264","hevc","web","dl","dl-","bluray")]
    year = ""
    for t in toks:
        if re.fullmatch(r"(19|20)\d{2}", t):
            year = t
            toks.remove(t)
            break
    return toks, year


def downloadhub_watchlist(limit=40):
    """Return fresh DownloadHub titles (slugs) for the watched categories."""
    base = _dhub_live_base()
    if not base:
        print("  [dh] no live DownloadHub base", file=sys.stderr)
        return []
    seen, titles = set(), []
    for cat in DHUB_CATS:
        try:
            page = requests.get(f"{base}/category/{cat}/", headers=UA, timeout=20).text
        except Exception:
            continue
        for slug in re.findall(r'href="' + re.escape(base) + r'/([a-z0-9\-]+)"', page):
            if slug in ("category", "form", "page") or "/" in slug:
                continue
            if slug in seen:
                continue
            seen.add(slug)
            toks, year = _slug_tokens(slug)
            if not toks:
                continue
            titles.append({
                "slug": slug,
                "tokens": toks,
                "year": year,
                "title": " ".join(toks).title() if toks else slug,
                "dh_url": f"{base}/{slug}",
                "category": cat,
            })
    print(f"  [dh] base={base} | {len(titles)} fresh titles", file=sys.stderr)
    return titles[: limit * 2]


def match_magnets(dh_titles, tb_base, need=15):
    """For each DownloadHub title, find a real magnet on 1TamilVB.

    1TamilVB's homepage topic links already carry the release name; we match a
    DownloadHub title to a 1TamilVB topic by shared name tokens, then pull the
    magnet from that topic page. Only titles that actually have a magnet count.
    """
    home = requests.get(tb_base + "/", headers=UA, timeout=30).text
    topic_links = list(set(re.findall(r'href="([^"]*?/forums/topic/\d+[^"]*?)"', home)))

    def topic_tokens(link):
        slug = link.split("/forums/topic/")[-1]
        toks, year = _slug_tokens(slug)
        return toks, year, link

    indexed = []
    for link in topic_links:
        toks, year, _ = topic_tokens(link)
        if toks:
            indexed.append((set(toks), year, toks, link))

    out, done = [], set()
    for dh in dh_titles:
        if len(out) >= need:
            break
        if dh["slug"] in done:
            continue
        dhset = set(t for t in dh["tokens"] if len(t) >= 3)
        if not dhset:
            continue
        best, best_score = None, 0
        for tset, ty, ttoks, link in indexed:
            # require the year to match (or missing on one side) and >=2 shared
            # significant tokens.
            inter = dhset & tset
            if len(inter) < 2:
                continue
            # weight by overlap ratio of the shorter title
            ratio = len(inter) / min(len(dhset), len(tset))
            yr_ok = (not dh["year"]) or (not ty) or (dh["year"] == ty)
            score = ratio * (2.0 if yr_ok else 0.5)
            if score > best_score:
                best, best_score = link, score
        if not best or best_score < 1.0:
            continue
        try:
            page = requests.get(best, headers=UA, timeout=25)
        except Exception:
            continue
        mags = MAGNET_RE.findall(page.text)
        if not mags:
            continue
        toks, year, _ = topic_tokens(best)
        clean = clean_title(best.split("/forums/topic/")[-1])
        res = "2160p" if re.search(r"2160p|4k", best, re.I) else ("1080p" if re.search(r"1080p", best, re.I) else "720p")
        quality = "Web-DL" if re.search(r"web-dl|webdl|webrip", best, re.I) else "BluRay"
        langs = [l.lower() for l in re.findall(r"\b(hindi|tamil|telugu|kannada|malayalam)\b", best, re.I)]
        out.append({
            "title": dh["title"] or clean,
            "year": dh["year"] or year,
            "source": "1TamilVB(via DownloadHub)",
            "quality": quality,
            "res": res,
            "langs": langs,
            "magnets": sorted(set(mags)),
            "topic_url": best,
            "poster": poster_from_page(page.text),
            "watchlist": "DownloadHub",
            "updated": time.strftime("%Y-%m-%d"),
        })
        done.add(dh["slug"])
        time.sleep(0.2)
    print(f"  [dh] matched {len(out)} DownloadHub titles to real magnets", file=sys.stderr)
    return out


# ---- Web fallback: for titles NOT on 1TamilVB, hunt real magnets anywhere --
# Keyless DuckDuckGo HTML (works on GitHub Actions) + safe torrent/mirror hosts.
WEB_HOST_ALLOW = ("eztv.lol", "rarbg", "rarbg.proxyninja", "1331x", "sukebei",
                  "knaben", "ext.to", "torrentz", "thepiratebay", "1tamilmv",
                  "tamilmv", "bitcitt", "nyaa", "filmzi", "moviesclub",
                  "martinpartitions", "webworldhd", "torrent", "1337x",
                  "mini4k", "sukebeii", "btetron", "torrentgalaxy", "tgbt",
                  "yts", "rarshare")
MAGNET_FULL = re.compile(r'(magnet:\?xt=urn:btih:[A-Fa-f0-9]{40}(?:&tr=[^"\s<>\\]+)*)', re.I)
DDG_URL = "https://html.duckduckgo.com/html/"


def _in_web_allow(host):
    h = (host or "").lower()
    return any(a in h for a in WEB_HOST_ALLOW)


def _ddg_search(query, limit=12):
    """Keyless DuckDuckGo HTML search. Returns [{url,title,desc}...]. No API key,
    works from a plain python interpreter (GitHub Actions) — no Hermes import."""
    import urllib.parse
    params = urllib.parse.urlencode({"q": query, "kl": "us-en"})
    r = requests.get(DDG_URL, params=params, headers=UA, timeout=15)
    if r.status_code != 200:
        return []
    # Each result block: <a ... result__a...>Title</a> + <td class="result__url"...>
    titles = re.findall(r'result__a[^>]*>([^<]+)</a>', r.text)
    urls = re.findall(r'class="result__url"[^>]*>(.*?)</td>', r.text)
    descs = re.findall(r'result__snippet[^>]*>(.*?)</(?:td|div)>', r.text, re.S)
    out = []
    for i in range(min(len(urls), limit)):
        raw = re.sub(r'<[^>]+>', '', urls[i]).strip()
        # ddg urls are sometimes absolute, sometimes relative
        u = raw
        if u.startswith("/"):
            u = "https://duckduckgo.com" + u
        out.append({"url": u,
                    "title": re.sub(r'<[^>]+>', '', titles[i]) if i < len(titles) else "",
                    "desc": re.sub(r'<[^>]+>', '', descs[i]) if i < len(descs) else ""})
    return out


def find_magnet_web(name, year=""):
    """Search the open web for a real magnet for a DownloadHub title.

    Runs a keyless DuckDuckGo search for "<name> <year> web-dl magnet", then
    extracts a genuine magnet link from the first result on a trusted
    torrent/mirror host. Only a magnet with a real 40-hex infohash is
    returned. Works on GitHub Actions (no Hermes/`hermes_tools` dependency).
    """
    q = f"{name} {year} web-dl magnet".strip() if year else f"{name} web-dl magnet"
    try:
        hits = _ddg_search(q, limit=12)
    except Exception as e:
        print(f"   [web] ddg fail {name}: {type(e).__name__}", file=sys.stderr)
        return None
    for h in hits:
        u = h.get("url", "")
        blob = (u + " " + h.get("title", "") + " " + h.get("desc", "")).lower()
        if not (_in_web_allow(urlparse(u).netloc) or "magnet" in blob or "btih" in blob):
            continue
        try:
            page = requests.get(u, headers=UA, timeout=15, allow_redirects=True).text
        except Exception:
            continue
        mags = MAGNET_FULL.findall(page)
        if mags:
            best = max(mags, key=len)
            print(f"   [web] {name} -> magnet from {urlparse(u).netloc}", file=sys.stderr)
            return {"magnet": best, "from": urlparse(u).netloc, "url": u}
    return None


def fill_web_fallback(dh_titles, tb_matched, need=15):
    """For DownloadHub titles not matched on 1TamilVB, look for a magnet anywhere.

    Fills up to `need` extra entries, tagged `source: "Web"` + `web_from: <host>`
    so the card shows where the magnet came from. Titles already in
    `tb_matched` are skipped. Rate-limited (~0.5s between lookups).
    """
    tb_titles = {m["title"].lower() for m in tb_matched}
    out, done = [], set()
    for dh in dh_titles:
        if len(out) >= need:
            break
        key = dh["slug"]
        if key in done or dh["title"].lower() in tb_titles:
            continue
        r = find_magnet_web(dh["title"], dh.get("year", ""))
        done.add(key)
        if not r:
            continue
        toks, year = _slug_tokens(dh["slug"])
        res = "2160p" if re.search(r"2160p|4k|uhd", dh["slug"], re.I) else "1080p"
        out.append({
            "title": dh["title"],
            "year": dh.get("year") or year,
            "source": "Web",
            "quality": "Web-DL",
            "res": res,
            "langs": ["hindi"] if dh.get("category") in ("bollywood-movies", "hindi-tv-shows") else [],
            "magnets": [r["magnet"]],
            "topic_url": r["url"],
            "web_from": r["from"],
            "poster": "",
            "watchlist": "DownloadHub (web fallback)",
            "updated": time.strftime("%Y-%m-%d"),
        })
        time.sleep(0.5)
    print(f"  [web] filled {len(out)} extra titles via web fallback", file=sys.stderr)
    return out


def placeholder(title):
    """Dark-navy/gold placeholder poster so every card always has an image."""
    letters = [ch for ch in title.upper() if ch.isalpha()]
    initials = "".join(letters[:2]).strip() or "?"
    return f"https://placehold.co/400x600/0b1a2f/d4a74a/png?text={initials}&font=playfair-display"


# ---- YouTube trailer: keyless, works on GitHub Actions (no API key) -------
def youtube_trailer(title, year=""):
    """Return a youtube.com/embed/<id> URL for the movie's official trailer.

    Keyless: hits the youtube results page and grabs the first videoId.
    Falls back to None when no video is found.
    """
    q = f"{title} {year} official trailer" if year else f"{title} trailer"
    try:
        r = requests.get(
            "https://www.youtube.com/results",
            params={"search_query": q},
            headers=UA, timeout=12,
        )
        vids = re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', r.text)
        # filter out the obvious shorts/livestream markers by picking the first
        # stable one (youtube puts the main match first).
        if vids:
            return f"https://www.youtube.com/embed/{vids[0]}"
    except Exception:
        pass
    return None


# Poster: the movie poster embedded in the 1TamilVB post body lives on
# pixelbb.com (or i.pinimg.com) — the FIRST non-site image after the post's
# own logo. This is reliable and needs no API key.
PIXELBB = re.compile(r'(https://www\.pixelbb\.com/[^"\s\)]+\.(?:jpg|jpeg|png|webp))', re.I)
PINIMG  = re.compile(r'(https://i\.pinimg\.com/[^"\s\)]+\.(?:jpg|jpeg|png|webp))', re.I)


def poster_from_page(page_text):
    m = PIXELBB.search(page_text) or PINIMG.search(page_text)
    return m.group(1) if m else ""


def esc(s):
    return html_mod.escape(str(s))


def _tokens_for_sim(m):
    """Title tokens (lowercased, stopwords stripped) used for similar matching."""
    stop = {"the","a","an","ka","ki","ke","and","&","of","in","on"}
    return {t for t in re.split(r"\W+", m["title"].lower()) if t and t not in stop}

def write_github_page(movies, out):
    cards = []
    for i, m in enumerate(movies):
        poster = m.get("poster") or placeholder(m["title"])
        onerror = 'this.onerror=null;this.src=' + json.dumps(placeholder(m["title"]))
        # Copyable magnet: a click copies the FULL magnet string to the clipboard
        # so the user can paste it straight into Elementum/Torrest in Kodi.
        mags = "".join(
            f'<button class="magnet" data-magnet="{mg}" onclick="copyMagnet(this)" title="Click to copy magnet">Magnet {j+1} &middot; copy</button>'
            f'<button class="stream" data-magnet="{mg}" onclick="streamMagnet(this)" title="Play in browser">&#9654; Play</button>'
            for j, mg in enumerate(m["magnets"][:3])
        ) or "<span class='nomag'>no magnets</span>"
        # YouTube trailer (open in a modal or new tab)
        trailer_html = (
            f'<button class="trailer" data-trailer="{m["trailer"]}" onclick="playTrailer(this.dataset.trailer)">&#9658; Trailer</button>'
            if m.get("trailer") else ""
        )
        lang_tag = "+".join(m.get("langs", [])[:3])
        tags = "".join(f"<span>{esc(x)}</span>" for x in [m["res"], m["quality"], lang_tag, f"{len(m['magnets'])}"])
        if m.get("watchlist"):
            tags += f'<span class="dh">via {esc(m["watchlist"])}</span>'
        # data attrs for JS filtering + similar
        toks = _tokens_for_sim(m)
        data = (f'data-id="{i}" data-title="{esc(m["title"].lower())}" '
                f'data-year="{m.get("year","")}" data-res="{esc(m["res"])}" '
                f'data-lang="{esc(lang_tag.lower())}" '
                f'data-tokens="{esc(",".join(sorted(toks)))}"')
        cards.append(f"""<div class="card" {data}>
  <div class="poster"><img src="{poster}" alt="{esc(m['title'])}" loading="lazy" onerror="{onerror}"></div>
  <div class="info">
    <h3>{esc(m['title'])} <span class="yr">{m['year'] or ''}</span></h3>
    <div class="tags">{tags}</div>
    <div class="actions">{mags}{trailer_html}</div>
    <a class="topic" href="{m['topic_url']}" target="_blank">View release</a>
    <button class="sim" data-i="{i}" onclick="showSimilar(this)">&#10024; Similar</button>
    <div class="simpanel" id="sim-{i}"></div>
  </div>
</div>""")

    # Pre-compute similar sets (shared title tokens OR same primary language),
    # exclude self, rank by token-overlap count desc.
    by_token = {}
    for i, m in enumerate(movies):
        for t in _tokens_for_sim(m):
            by_token.setdefault(t, set()).add(i)
    lang_map = {}
    for i, m in enumerate(movies):
        for L in (m.get("langs") or ["any"])[:1]:
            lang_map.setdefault(L, set()).add(i)
    similar = []
    for i, m in enumerate(movies):
        toks = _tokens_for_sim(m)
        score = {}
        for t in toks:
            for j in by_token.get(t, ()):
                if j != i: score[j] = score.get(j, 0) + 1
        for j in lang_map.get((m.get("langs") or ["any"])[0], ()):
            if j != i: score[j] = score.get(j, 0) + 1
        top = sorted(score, key=lambda j: -score[j])[:5]
        similar.append([{"i": j, "title": movies[j]["title"], "year": movies[j].get("year","")} for j in top])
    similar_json = json.dumps(similar)

    n = len(movies)
    today = time.strftime("%Y-%m-%d")
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Latest WEB-DL &middot; Hindi / Tamil / Telugu</title>
<link rel="manifest" href="manifest.json">
<link rel="icon" type="image/png" sizes="16x16" href="favicon.png">
<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">
<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png">
<meta name="theme-color" content="#0b1a2f">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<style>
:root{{{{--navy:#0b1a2f;--gold:#d4a74a;--bg:#0a1424;--card:#12213a;--card2:#16263f;--text:#e8eefc;--muted:#8aa0c4}}}}
*{{{{box-sizing:border-box}}}}
body{{{{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text)}}}}
header{{{{padding:32px 20px 6px;max-width:1240px;margin:0 auto}}}}
header h1{{{{margin:0;font-size:28px;font-weight:700;color:var(--gold);letter-spacing:-.3px}}}}
header p{{{{color:var(--muted);margin:8px 0 0;font-size:14px}}}}
.searchwrap{{{{max-width:1240px;margin:14px auto 4px;padding:0 20px;display:flex;gap:8px;flex-wrap:wrap}}}}
#q{{{{flex:1;min-width:200px;background:#0f1f38;border:1px solid #1c3050;color:var(--text);font-size:15px;padding:11px 14px;border-radius:12px;outline:none}}}}
#q:focus{{{{border-color:var(--gold)}}}}
.sel{{{{background:#0f1f38;border:1px solid #1c3050;color:var(--text);font-size:13px;padding:10px 12px;border-radius:12px;outline:none}}}}
#count{{{{color:var(--muted);font-size:13px;padding:0 20px;max-width:1240px;margin:6px auto;display:block}}}}
.grid{{{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:20px;max-width:1320px;margin:0 auto;padding:14px 20px 60px}}}}
.card{{{{position:relative;background:linear-gradient(160deg,var(--card2),var(--card));border:1px solid #1c3050;border-radius:18px;overflow:hidden;display:flex;flex-direction:column;min-height:430px;transition:transform .18s ease,box-shadow .18s ease,border-color .18s}}}}
.card.hide{{{{display:none}}}}
.card:hover{{{{transform:translateY(-5px);box-shadow:0 16px 36px rgba(0,0,0,.55);border-color:var(--gold)}}}}
.poster{{{{position:relative;width:100%;aspect-ratio:2/3;background:#1a2b48;overflow:hidden}}}}
.card .poster img{{{{width:100%;height:100%;object-fit:cover;display:block;transition:transform .3s ease}}}}
.card:hover .poster img{{{{transform:scale(1.05)}}}}
.poster::after{{{{content:"";position:absolute;inset:0;background:linear-gradient(180deg,transparent 55%,rgba(6,12,22,.85));pointer-events:none}}}}
.playchip{{{{position:absolute;left:0;right:0;bottom:10px;margin:0 auto;width:max-content;padding:5px 12px;background:rgba(212,167,74,.92);color:#0b1a2f;font-size:11px;font-weight:700;border-radius:20px;z-index:2;letter-spacing:.3px}}}}
.info{{{{padding:14px 14px 16px;flex:1;display:flex;flex-direction:column}}}}
h3{{{{font-size:15px;font-weight:600;margin:0 0 6px;line-height:1.3}}}}
.yr{{{{color:var(--muted);font-size:13px;font-weight:400;margin-left:4px}}}}
.tags{{{{margin-top:auto}}}}
.tags span{{{{display:inline-block;background:#1c3050;color:#bcd0f0;font-size:11px;padding:3px 9px;border-radius:20px;margin:0 4px 4px 0}}}}
.actions{{{{margin-top:10px;display:flex;flex-wrap:wrap;gap:5px}}}}
button.magnet{{{{display:inline-block;appearance:none;background:var(--gold);color:#0b1a2f;font-size:12px;font-weight:600;border:none;padding:6px 11px;border-radius:8px;cursor:pointer;transition:filter .15s;line-height:1.2}}}}
button.magnet:hover{{{{filter:brightness(1.08)}}}}
button.magnet.copied{{{{background:#4be0a1;color:#06281a}}}}
button.stream{{{{display:inline-block;appearance:none;background:#1c3050;color:#e8eefc;font-size:12px;font-weight:600;border:1px solid #2a4470;padding:6px 10px;border-radius:8px;cursor:pointer;transition:all .15s;line-height:1.2}}}}
button.stream:hover{{{{color:var(--gold);border-color:var(--gold)}}}}
button.trailer{{{{display:inline-block;appearance:none;background:#1c3050;color:#bcd0f0;font-size:12px;font-weight:600;border:1px solid #1c3050;padding:6px 11px;border-radius:8px;cursor:pointer;transition:all .15s;line-height:1.2}}}}
button.trailer:hover{{{{color:var(--gold);border-color:var(--gold)}}}}
.nomag{{{{color:var(--muted);font-size:12px;padding:3px 4px}}}}
a.topic{{{{color:var(--muted);font-size:11px;text-decoration:underline;margin-top:9px;display:inline-block;width:fit-content}}}}
.sim{{{{margin-top:9px;appearance:none;background:transparent;border:1px solid #1c3050;color:var(--muted);font-size:11px;padding:5px 10px;border-radius:8px;cursor:pointer;width:fit-content;transition:all .15s}}}}
.sim:hover{{{{color:var(--gold);border-color:var(--gold)}}}}
.simpanel{{{{margin-top:8px;display:none}}}}
.simpanel.show{{{{display:block}}}}
.simpanel a{{{{display:block;color:#bcd0f0;font-size:12px;padding:4px 0;border-bottom:1px solid #1c3050;text-decoration:none}}}}
.simpanel a:last-child{{{{border-bottom:none}}}}
.simpanel a:hover{{{{color:var(--gold)}}}}
.simpanel .lbl{{{{color:var(--muted);font-size:10px;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;display:block}}}}
.toast{{{{position:fixed;bottom:24px;left:50%;transform:translateX(-50%) translateY(30px);background:var(--gold);color:#0b1a2f;font-weight:600;font-size:13px;padding:10px 18px;border-radius:10px;opacity:0;pointer-events:none;transition:all .25s;z-index:50;box-shadow:0 6px 20px rgba(0,0,0,.4)}}}}
.toast.show{{{{opacity:1;transform:translateX(-50%) translateY(0)}}}}
.modal{{{{display:none;position:fixed;inset:0;background:rgba(4,8,15,.92);z-index:60;align-items:center;justify-content:center;padding:16px}}}}
.modal.show{{{{display:flex}}}}
.modal .box{{{{width:100%;max-width:720px;aspect-ratio:16/9;background:#000;border-radius:12px;overflow:hidden;position:relative;box-shadow:0 20px 60px rgba(0,0,0,.6)}}}}
.modal .box iframe{{{{width:100%;height:100%;border:0;display:block}}}}
.modal .close{{{{position:absolute;top:10px;right:10px;background:rgba(0,0,0,.6);color:#fff;border:none;font-size:14px;width:34px;height:34px;border-radius:50%;cursor:pointer;z-index:2}}}}
footer{{{{text-align:center;color:var(--muted);padding:0 20px 44px;font-size:13px;max-width:1320px;margin:0 auto}}}}
</style></head>
<body>
<header>
  <h1>Latest WEB-DL / BluRay &middot; Hindi / Tamil / Telugu</h1>
  <p>Auto-updated feed &middot; {n} titles &middot; {today} &middot; Click a Magnet to open in Kodi (Elementum/Torrest) or a torrent client</p>
</header>
<div class="searchwrap">
  <input id="q" type="search" placeholder="Search by title, year, language, quality… (e.g. 'Ghamasaan', 'hindi 1080p', '2026')" oninput="filter()">
  <select id="flang" class="sel" onchange="filter()"><option value="">All languages</option></select>
  <select id="fres" class="sel" onchange="filter()"><option value="">All quality</option></select>
</div>
<span id="count" style="display:none"></span>
<div class="grid" id="grid">
{chr(10).join(cards)}
</div>
<div id="toast" class="toast"></div>
<div id="player" style="display:none;position:fixed;inset:0;background:rgba(3,6,12,.96);z-index:70;flex-direction:column;align-items:center;justify-content:center;padding:16px">
  <div style="width:100%;max-width:920px">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
      <span style="color:var(--gold);font-weight:600;font-size:14px">In-browser player &middot; WebTorrent</span>
      <button onclick="closePlayer()" style="appearance:none;background:#1c3050;color:#e8eefc;border:none;font-size:13px;padding:7px 14px;border-radius:8px;cursor:pointer">&times; Close</button>
    </div>
    <video id="pvideo" controls style="width:100%;max-height:70vh;background:#000;border-radius:12px"></video>
    <div id="pstatus" style="color:var(--muted);font-size:13px;margin-top:8px;text-align:center"></div>
  </div>
</div>
<div class="modal" id="modal">
  <div class="box">
    <button class="close" onclick="closeModal()">&times;</button>
    <iframe id="modal-iframe" src="" allow="autoplay; fullscreen" allowfullscreen></iframe>
  </div>
</div>
<script src="https://cdn.jsdelivr.net/npm/webtorrent@latest/dist/webtorrent.min.js" crossorigin="anonymous"></script>
<script>
const SIM = {similar_json};
const CARDS = [...document.querySelectorAll('.card')];
// ---- magnet copy + toast ----
function showToast(msg){{
  var t=document.getElementById('toast'); t.textContent=msg; t.classList.add('show');
  clearTimeout(showToast._t); showToast._t=setTimeout(function(){{t.classList.remove('show');}},1800);
}}
function copyMagnet(btn){{
  var m=btn.dataset.magnet;
  function done(){{
    var old=btn.textContent; btn.classList.add('copied'); btn.innerHTML='&#10003; Copied';
    showToast('Magnet copied &middot; paste into Elementum/Torrest (Kodi) or any torrent client');
    setTimeout(function(){{btn.classList.remove('copied'); btn.innerHTML=old;}},1600);
  }}
  if(navigator.clipboard && navigator.clipboard.writeText){{
    navigator.clipboard.writeText(m).then(done,function(){{ fallback(); }});
  }} else {{ fallback(); }}
  function fallback(){{
    var ta=document.createElement('textarea'); ta.value=m; ta.style.position='fixed'; ta.style.opacity='0';
    document.body.appendChild(ta); ta.select();
    try{{document.execCommand('copy');}}catch(e){{}}
    document.body.removeChild(ta); done();
  }}
}}
// ---- trailer modal ----
function playTrailer(src){{
  var modal=document.getElementById('modal'); var f=document.getElementById('modal-iframe');
  f.src=src.replace('/embed/','/embed/')+'?autoplay=1';
  modal.classList.add('show');
}}
function closeModal(){{
  var modal=document.getElementById('modal'); var f=document.getElementById('modal-iframe');
  f.src=''; modal.classList.remove('show');
}}
document.getElementById('modal').addEventListener('click',function(e){{ if(e.target===this) closeModal(); }});
// ---- register service worker (PWA / installable) ----
if('serviceWorker' in navigator){{
  window.addEventListener('load',function(){{
    navigator.serviceWorker.register('service-worker.js').catch(function(){{}});
  }});
}}
// ---- WebTorrent in-browser player (stream a magnet directly in the tab) ----
function streamMagnet(btn){{
  var m=btn.dataset.magnet; if(!window.WebTorrent){{ showToast('WebTorrent not loaded yet &middot; try again in a sec'); return; }}
  openPlayer(m);
}}
function openPlayer(magnet){{
  var player=document.getElementById('player');
  player.style.display='flex';
  if(player._client){{ try{{player._client.destroy();}}catch(e){{}} player._client=null; }}
  var status=document.getElementById('pstatus');
  status.textContent='Starting WebTorrent client &middot; connecting to trackers…';
  var client=new WebTorrent();
  player._client=client;
  client.on('error',function(err){{ status.textContent='Player error: '+(err&&err.message?err.message:err); }});
  client.add(magnet,function(torrent){{
    if(!torrent) return;
    status.textContent='Fetching '+(torrent.name||'torrent')+' …';
    // pick the largest video file
    var vids=(torrent.files||[]).filter(function(f){{return /\.(mp4|m4v|mkv|avi|webm|mov|wmv|mpg|mpeg)$/i.test(f.name);}});
    var file=vids.sort(function(a,b){{return b.length-a.length;}})[0];
    if(!file){{ status.textContent='No playable video file found in this torrent (tried '+torrent.files.length+' files).'; return; }}
    status.textContent='Streaming "'+file.name+'" ('+(Math.round(file.length/1048576)/1000)+' MB) — starts once a few pieces download.';
    var el=document.getElementById('pvideo');
    var reader=file.createReadStream();
    var chunks=[]; reader.on('data',function(c){{chunks.push(c);}});
    reader.on('end',function(){{ el.src=URL.createObjectURL(new Blob(chunks)); el.load(); el.play().catch(function(){{}}); }});
  }});
}}
function closePlayer(){{
  var player=document.getElementById('player'); player.style.display='none';
  if(player._client){{ try{{player._client.destroy();}}catch(e){{}} player._client=null; }}
  document.getElementById('pvideo').src='';
}}
(function(){{
  var lsel = document.getElementById('flang'), rsel = document.getElementById('fres');
  var L = new Set(), R = new Set();
  CARDS.forEach(function(c){{
    c.dataset.lang.split(',').forEach(function(x){{ if(x.trim()) L.add(x); }});
    if(c.dataset.res) R.add(c.dataset.res);
  }});
  L.forEach(function(v){{ lsel.insertAdjacentHTML('beforeend','<option value="'+v+'">'+v+'</option>'); }});
  R.forEach(function(v){{ rsel.insertAdjacentHTML('beforeend','<option value="'+v+'">'+v+'</option>'); }});
}})();
function filter(){{
  var q = document.getElementById('q').value.toLowerCase().trim();
  var L = document.getElementById('flang').value;
  var R = document.getElementById('fres').value;
  var cnt = document.getElementById('count');
  var shown = 0;
  CARDS.forEach(function(c){{
    var hay = (c.dataset.title+' '+(c.dataset.year||'')+' '+c.dataset.lang+' '+(c.dataset.res||'')+' '+c.dataset.tokens).toLowerCase();
    var matchQ = !q || hay.indexOf(q) !== -1;
    var matchL = !L || c.dataset.lang.indexOf(L) !== -1;
    var matchR = !R || (c.dataset.res||'') === R;
    var ok = matchQ && matchL && matchR;
    c.style.display = ok ? '' : 'none';
    if(ok) shown++;
  }});
  cnt.style.display = (shown !== CARDS.length) ? 'block' : 'none';
  cnt.textContent = shown + ' of ' + CARDS.length + ' shown';
}}
function showSimilar(btn){{
  var i = +btn.dataset.i;
  var panel = document.getElementById('sim-'+i);
  var list = SIM[i] || [];
  if(!panel.classList.contains('show')){{
    panel.innerHTML = '<span class="lbl">Similar titles</span>' +
      (list.length ? list.map(function(s){{
        return '<a href="#c'+s.i+'" onclick="return jump('+s.i+')">'+s.title+' <em>'+(s.year||'')+'</em></a>';
      }}).join('') : '<a class="nonesim" style="color:var(--muted)">No close matches in current feed</a>');
    panel.classList.add('show');
    btn.textContent = '\u2728 Hide similar';
  }} else {{
    panel.classList.remove('show');
    btn.textContent = '\u2728 Similar';
  }}
}}
function jump(i){{
  var c = CARDS[i]; if(!c) return false;
  c.id = 'c'+i;
  c.scrollIntoView({{behavior:'smooth',block:'center'}});
  c.style.outline = '2px solid var(--gold)';
  setTimeout(function(){{ c.style.outline=''; }},1200);
  return false;
}}
</script>
<footer>Generated from 1TamilVB &middot; multi-language releases &middot; tap a Magnet to seed in a torrent client / Kodi. Use the search bar to filter; tap &#10024; Similar on any card for close matches.</footer>
</body></html>"""
    with open(out, "w") as f:
        f.write(html)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="feed.json")
    ap.add_argument("--html", default="index.html")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--dh-limit", type=int, default=15,
                    help="how many DownloadHub watchlist titles to pull real magnets for (0 = off)")
    ap.add_argument("--web-limit", type=int, default=15,
                    help="how many DownloadHub titles NOT on 1TamilVB to hunt magnets for via the open web (0 = off)")
    args = ap.parse_args()

    base = resolve_site("1tamilmv")
    if not base.startswith("http"):
        base = "https://" + base
    print(f"Live 1TamilVB mirror: {base}", file=sys.stderr)

    movies = scrape(base, args.limit)

    # Daily DownloadHub watchlist -> real magnets (the auto-add the user asked for)
    dh_titles = downloadhub_watchlist(args.dh_limit * 2) if args.dh_limit else []
    dh_matched = match_magnets(dh_titles, base, need=args.dh_limit) if args.dh_limit else []
    # dedupe against the main feed (same title+year) and append
    existing = {(m["title"].lower(), m["year"]) for m in movies}
    for d in dh_matched:
        key = (d["title"].lower(), d["year"])
        if key not in existing:
            existing.add(key)
            movies.append(d)
    print(f"DownloadHub watchlist: {len(dh_titles)} new titles -> {len(dh_matched)} with real magnets via 1TamilVB", file=sys.stderr)

    # Web fallback: DownloadHub titles 1TamilVB did NOT cover -> hunt a real
    # magnet anywhere on the open web (keyless DuckDuckGo, GitHub-Actions-safe).
    web_matched = []
    if args.web_limit and dh_titles:
        web_matched = fill_web_fallback(dh_titles, dh_matched, need=args.web_limit)
        for w in web_matched:
            key = (w["title"].lower(), w["year"])
            if key not in existing:
                existing.add(key)
                movies.append(w)
        print(f"Web fallback: {len(web_matched)} extra titles with real magnets from the open web", file=sys.stderr)
    movies.sort(key=lambda m: (m["title"], m["year"]))
    for m in movies:
        if not m["poster"]:
            m["poster"] = placeholder(m["title"])
        # YouTube trailer (keyless). One request per title — fine at feed size.
        m["trailer"] = youtube_trailer(m["title"], m.get("year", "")) or ""

    with open(args.json, "w") as f:
        json.dump(movies, f, indent=2)
    write_github_page(movies, args.html)

    print(f"\nWrote {len(movies)} titles -> {args.json} + {args.html}", file=sys.stderr)
    for m in movies[:30]:
        print(f"  - {m['title'][:44]:44} {m['res']:6} {m['quality']:8} {','.join(m['langs'])[:12]:12} | {len(m['magnets'])} magnet(s)", file=sys.stderr)


if __name__ == "__main__":
    main()
