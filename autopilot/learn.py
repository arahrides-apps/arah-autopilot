"""The learning step: reads how our Instagram posts did and lets the drafting favour the Reel styles that did best.

- Numbers come from the Instagram API (secrets IG_USER_ID + IG_ACCESS_TOKEN, with insights permission). Free, no AI calls.
- Without a working key nothing changes: styles keep rotating as before. This step never stops a run.
- Kept in data/insights.json, so results outlast the two weeks the queue keeps old posts.
"""
import json, re, datetime as dt, logging
from .config import ROOT, now as now_fn
from . import queue as Q

log = logging.getLogger("learn")
FILE = ROOT / "data" / "insights.json"
MIN_AGE_H = 48             # a post is judged once it has had two days
MIN_POSTS = 3              # a style is judged once three of its posts were measured
EXTRA = ["views", "reach", "saved", "shares"]

def load():
    try:
        return json.loads(FILE.read_text())
    except Exception:
        return {}

def _key(text):
    return re.sub(r"\s+", " ", text or "").strip().lower()[:80]

def _match(media, posts, pub, dec):
    """Instagram item -> our post id. Posts sent through Make have no media id, so match the caption and the time."""
    when = dt.datetime.strptime(media["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
    best = None
    for p in posts:
        v = pub.get(p["id"]) or {}
        if v.get("status") != "published" or not v.get("at"):
            continue
        if v.get("media_id") == media["id"]:
            return p["id"]
        if _key(media.get("caption")) != _key((dec.get(p["id"]) or {}).get("caption") or p.get("caption")):
            continue
        gap = abs((dt.datetime.fromisoformat(v["at"]) - when).total_seconds())
        if gap < 6 * 3600 and (best is None or gap < best[0]):
            best = (gap, p["id"])
    return best and best[1]

def _extra(ig, mid, reel):
    """Views, reach, saves, shares (and watch time for Reels). Needs the insights permission; {} without it."""
    names = EXTRA + (["ig_reels_avg_watch_time"] if reel else [])
    for ask in (names, EXTRA):
        try:
            j = ig._call("GET", f"{mid}/insights", metric=",".join(ask))
            return {d["name"]: (d.get("values") or [{}])[0].get("value", 0) for d in j.get("data", [])}
        except Exception:
            continue
    return {}

def collect(cfg, ig=None):
    """Read the latest 50 posts. -> notes for the run log."""
    from .instagram import IG
    ig = ig or IG(cfg)
    if not (ig.user and ig.token):
        return ["Learning is waiting: no Instagram access key is saved."]
    try:
        media = ig._call("GET", f"{ig.user}/media", limit=50,
                         fields="id,caption,media_product_type,timestamp,like_count,comments_count").get("data", [])
    except Exception as e:
        why = "the saved Instagram access key does not work" if "OAuth" in str(e) else str(e)[:120]
        return [f"Learning is waiting: {why}."]
    posts = Q.all_posts(); pub = Q.published(); dec = Q.decisions(); data = load(); by_id = {p["id"]: p for p in posts}
    for m in media:
        pid = _match(m, posts, pub, dec) or next((k for k, v in data.items() if v.get("media") == m["id"]), None)
        if not pid:
            continue
        old = data.get(pid, {}); p = by_id.get(pid, {})
        row = {"media": m["id"], "at": m["timestamp"], "type": p.get("type", old.get("type", "")),
               "template": p.get("template", old.get("template", "")),
               "likes": m.get("like_count", 0), "comments": m.get("comments_count", 0)}
        row.update(_extra(ig, m["id"], m.get("media_product_type") == "REELS"))
        data[pid] = row
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(data, indent=1))
    return summary(now_fn(cfg), data)

def _points(r):
    """What people did: sharing and saving count most, views a little."""
    return r.get("likes", 0) + 2 * r.get("comments", 0) + 3 * r.get("shares", 0) + 2 * r.get("saved", 0) + r.get("views", 0) / 50

def scores(field, now, data=None):
    """{style or post type: how it did against the usual post (1.0 = usual)}, only where enough posts were measured."""
    data = load() if data is None else data
    old = [r for r in data.values() if now - dt.datetime.strptime(r["at"], "%Y-%m-%dT%H:%M:%S%z") >= dt.timedelta(hours=MIN_AGE_H)]
    pts = sorted(_points(r) for r in old)
    usual = (pts[len(pts) // 2] if pts else 0) or 1
    got = {}
    for r in old:
        if r.get(field):
            got.setdefault(r[field], []).append(min(_points(r) / usual, 3.0))     # one lucky post does not decide
    return {k: sum(v) / len(v) for k, v in got.items() if len(v) >= MIN_POSTS}

def summary(now, data=None):
    out = []
    for field, label in (("template", "Reel style"), ("type", "kind of post")):
        s = scores(field, now, data)
        if len(s) > 1:
            best = max(s, key=s.get)
            out.append(f"Learning: best {label} so far is '{best}' ({s[best]:.1f}x the usual post).")
    return out or ["Learning: still collecting results."]
