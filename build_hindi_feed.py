#!/usr/bin/env python3
"""Build a Hindi WEB-DL 1080p/720p+ magnet feed for Kodi + GitHub Pages.

Source: 1TamilMV (live mirror auto-resolved via live_domains.resolve_site).
Filters:
  - Only WEB-DL / BluRay / Remux / WebRip (high quality)
  - EXCLUDES: HDTC, DVDrip, PreDVDRip, CAM, TS, HDTV
  - Resolutions: 1080p / 720p (or higher)
Output:
  - hindi_feed.json   (list of {title, year, source, quality, res, magnets[], topic_url, poster})
  - github_page.html  (a self-contained GitHub Pages page that renders the feed)
"""
import json, re, time, sys, argparse, os
import requests

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}

# Mirror resolver: prefer the shared live_domains module when present, else an
# inline fallback so this file is self-contained (GitHub Actions only has it).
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
        sys.path.insert(0, os.path.dirname(__file__))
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

# 1TamilMV forum IDs we care about (Hindi + Hindi-dubbed + Web series)
FORUMS = {
    "64": "Hindi Dubbed Movies",
    "63": "Hindi Movies",
    "70": "Web Series",
}

# Quality filter: what to KEEP
KEEP = re.compile(r"\b(web-dl|webdl|webrip|blu-ray|bluray|brrip|remux)\b", re.I)
# Resolution we want (1080p, 720p, 4k/2160p)
RES = re.compile(r"\b(2160p|4k|1080p|720p)\b", re.I)
# Quality filter: what to DROP
DROP = re.compile(r"\b(hdtc|dvdrip|pre-dvd|predvd|pre-dvdrip|cam|ts|hdtv)\b", re.I)

MAGNET_RE = re.compile(r"(magnet:\?xt=urn:btih:[A-Fa-f0-9]{40})")

def clean_title(t):
    """Strip release-code garbage from the forum topic title to a clean movie name."""
    t = t.replace("&#8217;", "'").replace("&amp;", "&").replace("&quot;", '"')
    # Remove size/audio/codec tags like "[Hindi + Eng] - 2.6GB - 1.2GB" / "ESub"
    t = re.sub(r"\s*-\s*(ESub|HSub|WSub)", "", t, flags=re.I)
    # Remove audio codec details: - (DD+5.1 - 640Kbps) - [Hindi + Eng]
    t = re.sub(r"\s*-\s*\(DD\+?5\.1[^)]*\)", "", t, flags=re.I)
    t = re.sub(r"\s*\[Hindi\+? ?Eng?\]", "", t, flags=re.I)
    t = re.sub(r"\s*\[.*?Hindi.*?\]", "", t, flags=re.I)  # [Hindi + Eng] style
    # Remove file sizes: 2.6GB - 1.2GB
    t = re.sub(r"\s*-\s*[\d.]+GB\b.*?$", "", t, flags=re.I)
    t = re.sub(r"\s*\d+\.\d+GB\s*-\s*\d+\.\d+GB.*?$", "", t, flags=re.I)
    t = re.sub(r"\s*-\s*[\d.]+\s*(GB|MB)\b.*?$", "", t, flags=re.I)
    # Remove leading "1080p & 720p" res tokens that got stuck on
    t = re.sub(r"^(WEB-DL|Web-DL|BluRay|Bluray|Remux|WebRip)\s*-\s*", "", t, flags=re.I)
    t = re.sub(r"^\s*(1080p|720p|2160p)\s*(&amp;|&|\s)?\s*", "", t, flags=re.I)
    # Remove any trailing "WEB-DL -" / "WEB-DL" / "BluRay" residue left at end
    t = re.sub(r"\s*-\s*(WEB-DL|Web-DL|BluRay|Bluray|WebRip|Remux)\s*$", "", t, flags=re.I)
    t = re.sub(r"\s*(WEB-DL|Web-DL|BluRay|Bluray|WebRip|Remux)\s*$", "", t, flags=re.I)
    t = re.sub(r"-\s*$", "", t)
    # Compress whitespace
    t = re.sub(r"\s+", " ", t).strip()
    return t

def scrape(base):
    movies = []
    seen = set()
    for fid, flabel in FORUMS.items():
        url = f"{base}/index.php?/forums/forum/{fid}-{flabel.lower().replace(' ','-')}.xml/"
        try:
            r = requests.get(url, headers=UA, timeout=25)
            r.raise_for_status()
            xml = r.text
        except Exception as e:
            print(f"  ! forum {fid} failed: {e}", file=sys.stderr)
            continue
        # Parse <item> blocks
        items = re.findall(r"<item>(.*?)</item>", xml, re.S)
        for it in items:
            title_raw = re.search(r"<title><!\[CDATA\[(.*?)\]\]></title>", it, re.S)
            link = re.search(r"<link>(.*?)</link>", it, re.S)
            desc = re.search(r"<description>(.*?)</description>", it, re.S)
            if not (title_raw and link):
                continue
            raw_title = title_raw.group(1)
            # Keep only high-quality
            if not KEEP.search(raw_title):
                continue
            if DROP.search(raw_title):
                continue
            if not RES.search(raw_title):
                continue
            clean = clean_title(raw_title)
            year_m = re.search(r"\((\d{4})\)", raw_title)
            year = year_m.group(1) if year_m else ""
            # Poster
            poster = ""
            if desc:
                p = re.search(r'data-src="([^"]*tmdb[^"]*|https://image\.tmdb\.org/[^"]*)"', desc.group(1))
                if not p:
                    p = re.search(r'(https://image\.tmdb\.org/[^"\s\)]+)', desc.group(1))
                if p:
                    poster = p.group(1)
            # Dedup by clean title+year
            key = (clean.lower(), year)
            if key in seen:
                continue
            seen.add(key)
            # Fetch the topic to get magnets
            magnets = []
            try:
                tr = requests.get(link.group(1).replace("&#", "&"), headers=UA, timeout=25)
                magnets = MAGNET_RE.findall(tr.text)
            except Exception:
                pass
            if not magnets:
                continue
            quality = "Web-DL" if re.search(r"web-dl|webdl|webrip", raw_title, re.I) else "BluRay"
            res = "2160p" if re.search(r"2160p|4k", raw_title, re.I) else ("1080p" if re.search(r"1080p", raw_title, re.I) else "720p")
            movies.append({
                "title": clean,
                "year": year,
                "source": "1TamilMV",
                "quality": quality,
                "res": res,
                "magnets": sorted(set(magnets)),
                "topic_url": link.group(1).replace("&#", "&"),
                "poster": poster,
                "updated": time.strftime("%Y-%m-%d"),
            })
    return movies

def write_github_page(movies, out):
    # A clean, self-contained GitHub Pages HTML that renders the JSON feed
    cards = []
    for m in movies:
        cards.append(f'''<div class="card">
  <img src="{m['poster'] or 'https://placehold.co/300x450/0b1a2f/d4a74a?text=Hindi'}" alt="{m['title']}">
  <div class="info">
    <h3>{m['title']} <span class="yr">{m['year']}</span></h3>
    <div class="tags"><span>{m['res']}</span><span>{m['quality']}</span><span>{len(m['magnets'])} magnets</span></div>
    <div class="mag">{"".join(f'<a class="magnet" href="{mg}" target="_blank">Magnet {i+1}</a>' for i, mg in enumerate(m["magnets"])) or "<span style='color:var(--muted)'>no magnets yet</span>"}</div>
    <a class="topic" href="{m['topic_url']}" target="_blank">View release</a>
  </div>
</div>''')
    html = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Latest Hindi WEB-DL 1080p/720p</title>
<style>
:root{{--navy:#0b1a2f;--gold:#d4a74a;--bg:#0b1a2f;--card:#12213a;--text:#e8eefc;--muted:#8aa0c4}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text)}}
header{{padding:28px 20px;max-width:1100px;margin:0 auto}}
header h1{{margin:0;font-size:26px;color:var(--gold)}}
header p{{color:var(--muted);margin:6px 0 0}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:16px;max-width:1100px;margin:0 auto;padding:0 20px 60px}}
.card{{background:var(--card);border-radius:10px;overflow:hidden;display:flex;flex-direction:column}}
.card img{{width:100%;height:200px;object-fit:cover;background:#1a2b48}}
.info{{padding:12px}}
h3{{font-size:15px;margin:0 0 8px;line-height:1.3}}
.yr{{color:var(--muted);font-size:13px}}
.tags span{{display:inline-block;background:#1c3050;color:var(--muted);font-size:11px;padding:2px 8px;border-radius:10px;margin-right:5px}}
.mag{{margin-top:10px}}
a.magnet{{display:inline-block;background:var(--gold);color:#0b1a2f;font-size:12px;font-weight:600;text-decoration:none;padding:5px 10px;border-radius:6px;margin:3px 4px 0 0}}
a.topic{{color:var(--muted);font-size:11px;text-decoration:underline;margin-top:8px;display:inline-block}}
</style></head>
<body>
<header>
  <h1>Latest Hindi WEB-DL 1080p/720p</h1>
  <p>Auto-updated feed &middot; WEB-DL / BluRay only (no HDTC, DVDrip, PreDVDRip) &middot; {len(movies)} titles &middot; {time.strftime("%Y-%m-%d")}</p>
</header>
<div class="grid">
{chr(10).join(cards)}
</div>
<p style="text-align:center;color:var(--muted);padding:0 20px 40px">Generated from 1TamilMV &middot; Click a Magnet to open in a torrent client / Kodi (Elementum/Torrest)</p>
</body></html>'''
    with open(out, "w") as f:
        f.write(html)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="hindi_feed.json")
    ap.add_argument("--html", default="hindi_page.html")
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()

    base = resolve_site("1tamilmv")
    if not base.startswith("http"):
        base = "https://" + base
    print(f"Live 1TamilMV mirror: {base}", file=sys.stderr)
    movies = scrape(base)
    # Sort: newest first is natural from the feed; dedupe already done
    movies = movies[:args.limit]
    with open(args.json, "w") as f:
        json.dump(movies, f, indent=2)
    write_github_page(movies, args.html)
    print(f"\nWrote {len(movies)} titles -> {args.json} + {args.html}", file=sys.stderr)
    for m in movies[:8]:
        q = [m['quality'] + ' ' + m['res']]
        print(f"  - {m['title'][:48]:50} ({m['year']}) {m['quality']} {m['res']} | {len(m['magnets'])} magnet(s)", file=sys.stderr)

if __name__ == "__main__":
    main()
