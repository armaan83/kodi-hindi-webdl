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
    """Turn a topic slug into a clean, readable title.

    Strips URL-encoding, the leading topic id, release-code garbage
    (WEB-DL, 4K/1080p/720p, Avc/Hevc, Dd5.1, Kbps, GB/MB, X264, ESub,
    ESub, etc.), and keeps: the movie/series name, year, and season/ep
    markers.
    """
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


def placeholder(title):
    """Dark-navy/gold placeholder poster so every card always has an image."""
    letters = [ch for ch in title.upper() if ch.isalpha()]
    initials = "".join(letters[:2]).strip() or "?"
    return f"https://placehold.co/400x600/0b1a2f/d4a74a/png?text={initials}&font=playfair-display"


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


def write_github_page(movies, out):
    cards = []
    for m in movies:
        poster = m.get("poster") or placeholder(m["title"])
        onerror = 'this.onerror=null;this.src=' + json.dumps(placeholder(m["title"]))
        mags = "".join(
            f'<a class="magnet" href="{mg}" target="_blank">Magnet {j+1}</a>'
            for j, mg in enumerate(m["magnets"][:4])
        ) or "<span style='color:var(--muted);font-size:12px'>no magnets</span>"
        lang_tag = "+".join(m.get("langs", [])[:3])
        tags = "".join(f"<span>{esc(x)}</span>" for x in [m["res"], m["quality"], lang_tag, f"{len(m['magnets'])} magnets"])
        cards.append(f"""<div class="card">
  <img src="{poster}" alt="{esc(m['title'])}" loading="lazy" onerror="{onerror}">
  <div class="info">
    <h3>{esc(m['title'])} <span class="yr">{m['year'] or ''}</span></h3>
    <div class="tags">{tags}</div>
    <div class="mag">{mags}</div>
    <a class="topic" href="{m['topic_url']}" target="_blank">View release</a>
  </div>
</div>""")

    n = len(movies)
    today = time.strftime("%Y-%m-%d")
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Latest WEB-DL &middot; Hindi / Tamil / Telugu</title>
<style>
:root{{--navy:#0b1a2f;--gold:#d4a74a;--bg:#0a1424;--card:#12213a;--card2:#16263f;--text:#e8eefc;--muted:#8aa0c4}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text)}}
header{{padding:32px 20px 12px;max-width:1240px;margin:0 auto}}
header h1{{margin:0;font-size:28px;font-weight:700;color:var(--gold);letter-spacing:-.3px}}
header p{{color:var(--muted);margin:8px 0 0;font-size:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:18px;max-width:1240px;margin:0 auto;padding:18px 20px 60px}}
.card{{background:linear-gradient(160deg,var(--card2),var(--card));border:1px solid #1c3050;border-radius:16px;overflow:hidden;display:flex;flex-direction:column;transition:transform .18s ease,box-shadow .18s ease}}
.card:hover{{transform:translateY(-4px);box-shadow:0 12px 30px rgba(0,0,0,.5);border-color:var(--gold)}}
.card img{{width:100%;aspect-ratio:2/3;object-fit:cover;background:#1a2b48;display:block}}
.info{{padding:14px 14px 16px;flex:1;display:flex;flex-direction:column}}
h3{{font-size:15px;font-weight:600;margin:0 0 6px;line-height:1.3}}
.yr{{color:var(--muted);font-size:13px;font-weight:400;margin-left:4px}}
.tags{{margin-top:auto}}
.tags span{{display:inline-block;background:#1c3050;color:#bcd0f0;font-size:11px;padding:3px 9px;border-radius:20px;margin:0 4px 4px 0}}
.mag{{margin-top:10px}}
a.magnet{{display:inline-block;background:var(--gold);color:#0b1a2f;font-size:12px;font-weight:600;text-decoration:none;padding:6px 11px;border-radius:8px;margin:3px 5px 0 0;transition:filter .15s}}
a.magnet:hover{{filter:brightness(1.08)}}
a.topic{{color:var(--muted);font-size:11px;text-decoration:underline;margin-top:9px;display:inline-block;width:fit-content}}
footer{{text-align:center;color:var(--muted);padding:0 20px 44px;font-size:13px;max-width:1240px;margin:0 auto}}
</style></head>
<body>
<header>
  <h1>Latest WEB-DL / BluRay &middot; Hindi / Tamil / Telugu</h1>
  <p>Auto-updated feed &middot; {n} titles &middot; {today} &middot; Click a Magnet to open in Kodi (Elementum/Torrest) or a torrent client</p>
</header>
<div class="grid">
{chr(10).join(cards)}
</div>
<footer>Generated from 1TamilVB &middot; multi-language releases &middot; tap a Magnet to seed in a torrent client / Kodi.</footer>
</body></html>"""
    with open(out, "w") as f:
        f.write(html)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="feed.json")
    ap.add_argument("--html", default="index.html")
    ap.add_argument("--limit", type=int, default=60)
    args = ap.parse_args()

    base = resolve_site("1tamilmv")
    if not base.startswith("http"):
        base = "https://" + base
    print(f"Live 1TamilVB mirror: {base}", file=sys.stderr)

    movies = scrape(base, args.limit)
    movies.sort(key=lambda m: (m["title"], m["year"]))
    for m in movies:
        if not m["poster"]:
            m["poster"] = placeholder(m["title"])

    with open(args.json, "w") as f:
        json.dump(movies, f, indent=2)
    write_github_page(movies, args.html)

    print(f"\nWrote {len(movies)} titles -> {args.json} + {args.html}", file=sys.stderr)
    for m in movies[:30]:
        print(f"  - {m['title'][:44]:44} {m['res']:6} {m['quality']:8} {','.join(m['langs'])[:12]:12} | {len(m['magnets'])} magnet(s)", file=sys.stderr)


if __name__ == "__main__":
    main()
