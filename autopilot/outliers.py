"""Today's outliers: every evening at 6 pm (ready for the nightly review), the short videos in our niche (Jamaica travel, road trips, car rental) that are doing far
better than their channel normally does, each one watched by Gemini and rewritten as an Arah Rides Reel.

How it works (free, no paid tools):
  1. YouTube Data API (free key, 10,000 units a day): recent short videos for each search in config.yaml -> outliers.queries,
     with their views and the channel's subscriber count. Outlier score = views / subscribers (a video seen by 5x more people
     than the channel has followers is spreading to strangers, which is exactly what a trial reel wants).
  2. Gemini watches the best ones from their YouTube link and explains why they work (the hook in the first 2 seconds, the
     format), then writes our own version: new words, same format, Jamaica places, Arah Rides offer. Nothing is copied.
  3. The list is saved to docs/outliers/latest.json and shown on the review page under "Today's outliers".
     Tap "Make this Reel" and the next draft builds it as a Reel (real Jamaica photos and clips, posted as a trial reel).
Without a YouTube key it still works: Gemini searches the web for this month's popular Jamaica travel Shorts instead
(no view counts then)."""
import os, re, json, datetime as dt, logging
from pathlib import Path
import requests
from . import queue as Q, config

log = logging.getLogger("outliers")
YT = "https://www.googleapis.com/youtube/v3"
OUT = Q.DOCS / "outliers"
NOTES = []


def _key(cfg):
    oc = cfg.get("outliers", {})
    return (os.environ.get(oc.get("key_env", "YOUTUBE_API_KEY")) or os.environ.get("GEMINI_API_KEY") or "").strip()


def _secs(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return (int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)) if m else 0


def _yt(path, key, **params):
    r = requests.get(f"{YT}/{path}", params=dict(params, key=key), timeout=30)
    if r.status_code != 200:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except Exception:
            msg = r.text
        raise RuntimeError(f"YouTube {r.status_code}: {re.sub('<[^>]+>', '', msg)[:160]}")
    return r.json()


def youtube_outliers(cfg, seen):
    """-> list of candidate videos with numbers, best outlier first."""
    oc = cfg.get("outliers", {})
    key = _key(cfg)
    if not key:
        raise RuntimeError("no YouTube key (add YOUTUBE_API_KEY in GitHub Settings → Secrets → Actions)")
    after = (dt.datetime.utcnow() - dt.timedelta(days=oc.get("days", 21))).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = {}
    for q in oc.get("queries", []):
        try:
            res = _yt("search", key, part="snippet", q=q, type="video", videoDuration="short", publishedAfter=after,
                      order="viewCount", maxResults=25, relevanceLanguage="en", safeSearch="strict")
        except RuntimeError as e:
            if not ids:
                raise
            NOTES.append(str(e)); break
        for it in res.get("items", []):
            vid = it["id"].get("videoId")
            if vid and vid not in seen:
                ids.setdefault(vid, q)
    if not ids:
        return []
    vids, chans = [], {}
    allids = list(ids)
    for i in range(0, len(allids), 50):
        for v in _yt("videos", key, part="snippet,statistics,contentDetails", id=",".join(allids[i:i + 50])).get("items", []):
            vids.append(v)
    cids = list({v["snippet"]["channelId"] for v in vids})
    for i in range(0, len(cids), 50):
        for c in _yt("channels", key, part="statistics", id=",".join(cids[i:i + 50])).get("items", []):
            st = c.get("statistics", {})
            chans[c["id"]] = 0 if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0))
    out = []
    off = re.compile(r"\bgta\b|grand theft|gameplay|gaming|video ?game|fortnite|minecraft|roblox|playstation|\bps5\b|xbox|\bmods?\b|cheat code|anime|prank|asmr", re.I)
    near = re.compile(r"jamaica|caribbean|island|travel|trip|vacation|holiday|beach|resort|road|drive|driving|rental|rent a car|airport|tour|food|vlog|negril|montego|ocho rios|kingston|bahamas|barbados|cancun|mexico|tulum|hawaii|aruba", re.I)
    for v in vids:
        st, sn = v.get("statistics", {}), v["snippet"]
        words = " ".join([sn.get("title", ""), sn.get("description", "")[:300], sn.get("channelTitle", ""), " ".join(sn.get("tags", [])[:15])])
        if off.search(words) or not near.search(words):
            continue                                       # games and off-topic videos that only matched a word in the search
        views = int(st.get("viewCount", 0)); subs = chans.get(sn["channelId"], 0)
        secs = _secs(v.get("contentDetails", {}).get("duration"))
        if views < oc.get("min_views", 20000) or not secs or secs > oc.get("max_seconds", 120):
            continue
        ratio = views / max(subs, 500)
        if ratio < oc.get("min_ratio", 3):
            continue
        out.append({"id": v["id"], "url": f"https://www.youtube.com/watch?v={v['id']}", "title": sn.get("title", ""),
                    "channel": sn.get("channelTitle", ""), "views": views, "subs": subs, "ratio": round(ratio, 1),
                    "likes": int(st.get("likeCount", 0) or 0), "comments": int(st.get("commentCount", 0) or 0), "seconds": secs,
                    "published": sn.get("publishedAt", "")[:10], "query": ids[v["id"]], "description": sn.get("description", "")[:600],
                    "thumb": f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg"})
    # a mix: the strongest outliers, but never more than 2 from one channel
    out.sort(key=lambda x: (-x["ratio"], -x["views"]))
    per, picked = {}, []
    for x in out:
        if per.get(x["channel"], 0) < 2:
            picked.append(x); per[x["channel"]] = per.get(x["channel"], 0) + 1
    return picked


def search_outliers(cfg, seen):
    """No YouTube key: Gemini (with Google Search) names this month's popular Shorts in our niche. No view counts."""
    from . import vision as V
    q = "; ".join(cfg.get("outliers", {}).get("queries", [])[:8])
    txt = V.search_web(
        "Find 10 YouTube Shorts published in the last 4 weeks that got far more views than usual for their channel, about: " + q +
        ". Reply with one line per video: the full YouTube link, then ' | ', then its title. Only real links you found.", 1500) or ""
    out = []
    for m in re.finditer(r"(?:youtube\.com/(?:shorts/|watch\?v=)|youtu\.be/)([\w-]{11})[^|\n]*\|?\s*([^\n]*)", txt):
        vid, title = m.group(1), m.group(2).strip()
        if vid in seen or any(o["id"] == vid for o in out):
            continue
        try:
            o = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"}, timeout=15).json()
        except Exception:
            o = {}
        out.append({"id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": o.get("title") or title, "channel": o.get("author_name", ""),
                    "views": None, "subs": None, "ratio": None, "query": "web search", "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"})
    return out


def _brief(cfg):
    b = cfg["brand"]
    return (f"Arah Rides ({b['site']}, Instagram {b['handle']}) is a car rental marketplace in Jamaica: 'the Airbnb of car rentals in Jamaica'. "
            "People choose the car they want to drive from real local hosts (never promise the 'exact car': the same make and model may be swapped in). "
            "Pick-up: Kingston offices, Norman Manley airport (KIN), Montego Bay offices, Sangster airport (MBJ), Ian Fleming airport (OCJ). "
            f"Low security deposits, {b.get('price_from', '')}. Pay with {b.get('pay_options', 'card')}. "
            f"Book in minutes on {b['site']} or WhatsApp Winston, our assistant ({b['whatsapp']}). "
            "Audience: visitors and Jamaicans abroad coming home (families, couples, groups). Tone: warm, local, confident, never pushy. "
            "Rules: Jamaica only; no smoking or drugs; no car dealership imagery; never say 'exact car'; no prices other than the ones given here.")


PROMPT = """Watch this short video. It is doing far better than its channel usually does.
1) Explain in plain words why it works: the hook in the first 2 seconds, the format, the pacing, the payoff.
2) Then write OUR OWN Reel for Arah Rides in the same format. New words only (never copy a sentence), Jamaican places,
   7-10 seconds, 4-5 short on-screen lines that land on a beat. It must make a traveller want to rent a car in Jamaica.

About us: {brief}

Reply with JSON only:
{{"hook": "what grabs attention in the first 2 seconds", "format": "2-4 word name of the format (e.g. POV, list, myth vs fact, before/after)",
 "why": "one or two sentences", "summary": "what happens in the video, 1-2 sentences",
 "arah": {{"title": "short name for this idea", "hook": "our first line on screen, max 9 words",
   "lines": [{{"line": "on-screen line, max 8 words", "sub": "supporting line, max 12 words, names a real place in Jamaica", "place": "Jamaican place", "show": "what the shot shows"}}],
   "caption": "Instagram caption, 2-4 short lines, ends with booking on arahrides.com or WhatsApp Winston, no hashtags",
   "hashtags": ["#five", "#rental", "#travel", "#jamaica", "#tags"],
   "film_this": "if we film it ourselves with a phone: 3 quick shots and what to say"}}}}"""


def study(cfg, item):
    """Gemini watches the video and writes our version. -> dict or None."""
    from . import vision as V
    if not V.ai_on():
        return None
    try:
        import os
        if os.environ.get("OUTLIERS_WATCH_VIDEO") == "1":      # watching a video costs about 20x more than reading its title and text
            parts = [{"file_data": {"file_uri": item["url"]}}, PROMPT.format(brief=_brief(cfg))]
        else:
            facts = (f"Title: {item.get('title','')}\nChannel: {item.get('channel','')}\nViews: {item.get('views','')} "
                     f"(channel subscribers {item.get('subs','')}), likes {item.get('likes','')}, comments {item.get('comments','')}, "
                     f"{item.get('seconds','')} seconds long\nDescription: {item.get('description','')}\n")
            parts = [facts + PROMPT.replace("Watch this short video.", "Read these details of a short video (you cannot see it; judge from the title, numbers and text).")
                     .format(brief=_brief(cfg))]
        txt = V.ask(parts, max_tokens=3000)
        m = re.search(r"\{.*\}", txt or "", re.S)
        d = json.loads(m.group(0)) if m else None
    except Exception as e:
        log.warning("could not study %s: %s", item["url"], e)
        return None
    if not d or not isinstance(d.get("arah"), dict) or not d["arah"].get("lines"):
        return None
    a = d["arah"]
    a["lines"] = [x for x in a["lines"] if isinstance(x, dict) and x.get("line")][:5]
    a["hashtags"] = [h if h.startswith("#") else "#" + h for h in (a.get("hashtags") or [])][:5]
    bad = re.compile(r"exact car|smok|weed|ganja|dealership", re.I)
    if bad.search(json.dumps(a)):
        return None
    return d


def run(cfg):
    """Finds and studies today's outliers. Saves docs/outliers/latest.json (+ a dated copy). -> (count, source)"""
    config.start_clock(dict(cfg, max_run_minutes=cfg.get("outliers", {}).get("max_minutes", 20)))
    OUT.mkdir(parents=True, exist_ok=True)
    seen_f = OUT / "seen.json"
    try:
        seen = set(json.loads(seen_f.read_text()))
    except Exception:
        seen = set()
    source, cands = "youtube", []
    try:
        cands = youtube_outliers(cfg, seen)
    except Exception as e:
        NOTES.append(f"YouTube numbers not available ({str(e)[:140]}); used a web search instead")
        source = "web search"
        try:
            cands = search_outliers(cfg, seen)
        except Exception as e2:
            NOTES.append(f"web search failed: {str(e2)[:120]}")
    keep = []
    for c in cands:
        if len(keep) >= cfg.get("outliers", {}).get("per_day", 8) or config.out_of_time(margin=60):
            break
        d = study(cfg, c)
        if d:
            c["study"] = d; keep.append(c)
    today = config.now(cfg).date().isoformat()
    data = {"date": today, "source": source, "items": keep, "notes": NOTES[:4],
            "how": "Outlier = views ÷ the channel's subscribers in the last few weeks. Gemini watched each one and wrote our own version."}
    (OUT / "latest.json").write_text(json.dumps(data, indent=1))
    (OUT / f"{today}.json").write_text(json.dumps(data, indent=1))
    seen |= {c["id"] for c in keep}
    seen_f.write_text(json.dumps(sorted(seen)[-800:]))
    for f in sorted(OUT.glob("20*.json"))[:-30]:                    # a month of history is enough
        f.unlink(missing_ok=True)
    return len(keep), source


def summary():
    """One line for the phone notification."""
    try:
        d = json.loads((OUT / "latest.json").read_text())
    except Exception:
        return "Today's outliers: nothing new"
    it = d.get("items", [])
    if not it:
        return "Today's outliers: nothing new today"
    top = it[0]
    num = f" ({top['views']:,} views, {top['ratio']}x their audience)" if top.get("views") else ""
    return f"{len(it)} ideas ready. Top: \"{top['study']['arah'].get('title') or top['title']}\"{num}. Tap to pick the ones to make."


# ---------------------------------------------------------------- the ones you picked on the review page
def picked():
    """Outlier ideas you tapped 'Make this Reel' on and that are not yet in a post (in the queue or already published)."""
    out = []
    dec_dir = Q.DOCS / "decisions"
    used = _used()
    live = _posts_with_outliers()
    for f in sorted(dec_dir.glob("outlier-*.json")) if dec_dir.exists() else []:
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        if d.get("decision") != "make":
            continue
        oid = d["id"].split("outlier-", 1)[1]
        if oid in live or used.get(oid) == "published":
            continue
        idea = d.get("idea") or _find_idea(oid)
        if idea:
            out.append((oid, idea))
    return out


def _find_idea(oid):
    for f in sorted(OUT.glob("*.json"), reverse=True):
        if f.name == "seen.json":
            continue
        try:
            for it in json.loads(f.read_text()).get("items", []):
                if it["id"] == oid:
                    return it
        except Exception:
            pass
    return None


def _used():
    f = config.ROOT / "data" / "outliers_used.json"
    try:
        return json.loads(f.read_text())
    except Exception:
        return {}


def mark_published(oid):
    f = config.ROOT / "data" / "outliers_used.json"
    d = _used(); d[oid] = "published"
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d, indent=0))


def _posts_with_outliers():
    ids = set()
    for f in (Q.DOCS / "queue").glob("*.json"):
        try:
            day = json.loads(f.read_text())
            for p in (day.get("posts", day) if isinstance(day, dict) else day):
                if p.get("outlier"):
                    ids.add(p["outlier"])
        except Exception:
            pass
    return ids


def journey_from(idea):
    """The studied idea as a story the post builder understands (cover + beats + places)."""
    a = idea["study"]["arah"]
    lines = a["lines"][:4]
    return {"k": (idea["study"].get("format") or "TRENDING").upper()[:24], "h": a.get("hook") or a.get("title"),
            "beats": [[x["line"], x.get("sub") or x.get("place", "")] for x in lines],
            "places": [x.get("place") for x in lines], "theme": "road", "loc": (lines[0].get("place") if lines else None),
            "caption": a.get("caption", ""), "hashtags": a.get("hashtags", []), "title": a.get("title", "")}
