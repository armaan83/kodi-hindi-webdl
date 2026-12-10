#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Hindi WEB-DL (1TamilMV) — Kodi video addon.

Loads a JSON feed of the latest high-quality Hindi releases and, per title,
lets you pick:
  * Stream  — live host link (plays directly in Kodi)
  * Magnet  — 1TamilWEB-DL/BluRay magnet (plays via Elementum / Torrest)

No HDTC / DVDrip / PreDVDRip. Feed auto-updates from GitHub Pages.
"""
import json
import os
import sys
import urllib.parse
import urllib.request

import xbmc
import xbmcgui
import xbmcaddon
import xbmcplugin

ADDON = xbmcaddon.Addon()
ADDON_PATH = ADDON.getAddonInfo('path')
CACHE = os.path.join(ADDON_PATH, 'feed.json')
HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 else -1

# URL the addon pulls the JSON from. Set this in addon settings to your
# GitHub Pages .json so the stick stays current. Falls back to a local
# feed.json bundled with the addon if left blank.
FEED_URL = (ADDON.getSetting('feed_url') or '').strip()


def _fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=30).read()


def load_feed():
    """Try remote feed, cache it; fall back to cached/bundled local file."""
    if FEED_URL:
        try:
            data = _fetch(FEED_URL)
            with open(CACHE, 'wb') as f:
                f.write(data)
            return json.loads(data.decode('utf-8'))
        except Exception as e:
            print('HindiWEBDL: remote feed failed (%s), using cache' % e)
    try:
        with open(CACHE, 'rb') as f:
            return json.loads(f.read().decode('utf-8'))
    except Exception:
        return []


def pick_source(item_props):
    """Return (playback_url, kind) based on user choice: Stream or Magnet."""
    stream = item_props.get('stream_url', '')
    magnets = json.loads(item_props.get('magnets_json', '[]')) if item_props.get('magnets_json') else []
    choices = []
    if stream:
        choices.append('Stream (live host)')
    for i, mg in enumerate(magnets):
        choices.append('Magnet %d  (Elementum / Torrest)' % (i + 1))
    if not choices:
        return None
    if len(choices) == 1:
        chosen = 0
    else:
        dlg = xbmcgui.Dialog()
        chosen = dlg.select('How do you want to play it?', choices)
        if chosen < 0:
            return None
    if stream and chosen == 0:
        return stream, 'stream'
    # magnet selection
    mi = 0 if chosen == 0 else (chosen - 1)
    if 0 <= mi < len(magnets):
        return magnets[mi], 'magnet'
    return magnets[0], 'magnet'


def play(item_props):
    url, kind = pick_source(item_props)
    if not url:
        return

    if kind == 'magnet':
        # Route through Elementum: its plugin URL accepts the magnet as a
        # ?url= param and resolves it to a playable source (qBittorrent /
        # debrid / streaming). This is the reliable "play a torrent in
        # Kodi" path — pointing the Kodi player at the raw magnet directly
        # would fail.
        el = 'plugin://script.module.elementum/play/%s?magnet=%s' % (
            urllib.parse.quote(item_props.get('title', 'magnet')),
            urllib.parse.quote(url))
        li = xbmcgui.ListItem(label=item_props.get('title', 'Magnet'))
        li.setProperty('IsPlayable', 'true')
        li.setInfoType('movie')
        li.setProperty('title', item_props.get('title', ''))
        li.setProperty('year', item_props.get('year', ''))
        li.setProperty('plot', (item_props.get('quality', 'WEB-DL') + ' ' + item_props.get('res', '')).strip())
        # Open Elementum to resolve this magnet.
        xbmcplugin.setResolvedUrl(HANDLE, False, listitem=li)
        xbmc.executebuiltin('RunPlugin(%s)' % el)
        return

    # kind == 'stream': direct host link
    li = xbmcgui.ListItem(label=item_props.get('title', 'Stream'))
    li.setProperty('IsPlayable', 'true')
    li.setInfoType('movie')
    li.setProperty('title', item_props.get('title', ''))
    li.setProperty('year', item_props.get('year', ''))
    li.setProperty('plot', (item_props.get('quality', 'WEB-DL') + ' ' + item_props.get('res', '')).strip())
    xbmcplugin.setResolvedUrl(HANDLE, True, listitem=li)
    xbmc.Player().playurl(url)


def show_list(feed):
    for i, m in enumerate(feed):
        title = m.get('title', 'Untitled')
        year = m.get('year', '')
        label = '%s%s' % (title, (' (' + year + ')') if year else '')
        li = xbmcgui.ListItem(label=label, thumbnailImage=m.get('poster', ''))
        li.setProperty('IsPlayable', 'true')
        li.setProperty('title', title)
        li.setProperty('year', year)
        li.setProperty('res', m.get('res', ''))
        li.setProperty('quality', m.get('quality', 'Web-DL'))
        li.setProperty('stream_url', m.get('stream_url', ''))
        li.setProperty('magnets_json', json.dumps(m.get('magnets', [])))
        # Actionable URL: re-invoke this addon in "pick" mode
        u = 'plugin://%s?mode=pick&i=%d' % (ADDON.getAddonId(), i)
        xbmcplugin.addDirectoryItem(HANDLE, u, li)
    xbmcplugin.endOfDirectory(HANDLE)


def main():
    params = {}
    if len(sys.argv) > 3:
        for p in sys.argv[3].split('&'):
            if '=' in p:
                k, v = p.split('=', 1)
                params[k] = v
    mode = params.get('mode', 'list')

    feed = load_feed()
    if mode == 'pick':
        try:
            i = int(params.get('i', 0))
        except ValueError:
            i = 0
        if 0 <= i < len(feed):
            # Re-list just this item's properties via a quick resolve
            props = {
                'title': feed[i].get('title', ''),
                'year': feed[i].get('year', ''),
                'res': feed[i].get('res', ''),
                'quality': feed[i].get('quality', ''),
                'stream_url': feed[i].get('stream_url', ''),
                'magnets_json': json.dumps(feed[i].get('magnets', [])),
            }
            play(props)
            return
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
    else:
        show_list(feed)


if __name__ == '__main__':
    main()
