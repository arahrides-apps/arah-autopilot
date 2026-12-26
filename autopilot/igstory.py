"""Puts every post that went out on Instagram in the Story as well: the Reel video when the post has one, else a tall picture of its cover.

- Only posts you approved, after they were published. State in docs/stories.json; a Story is noted before it is sent, so it never goes out twice.
- Make has no ready-made Story step, so this uses the Instagram API (secrets IG_USER_ID and IG_ACCESS_TOKEN). While that token does not
  work, Stories wait and everything else keeps posting. With stories.via_make: true they go to the Make webhook (media_type = STORIES).
"""
import datetime as dt, json, logging
from .config import ROOT
from .instagram import IG, IGError, WebhookPoster, wait_live

log = logging.getLogger("igstory")
FILE = ROOT / "docs" / "stories.json"

def tall(cover, out):
    """The 4:5 cover on a blurred copy of itself, 1080x1920."""
    from PIL import Image, ImageFilter, ImageEnhance
    im = Image.open(cover).convert("RGB"); w, h = im.size
    k = max(1080 / w, 1920 / h)
    bg = im.resize((round(w * k), round(h * k))); x, y = (bg.width - 1080) // 2, (bg.height - 1920) // 2
    bg = ImageEnhance.Brightness(bg.crop((x, y, x + 1080, y + 1920)).filter(ImageFilter.GaussianBlur(40))).enhance(.7)
    fg = im.resize((1080, round(h * 1080 / w)))
    bg.paste(fg, (0, (1920 - fg.height) // 2)); bg.save(out, quality=90)
    return out

def add_story_pictures(posts, docs):
    """At drafting time: a tall Story picture for each post that has no Reel."""
    for p in posts:
        if p.get("reel") or not p.get("images"):
            continue
        rel = p["images"][0].rsplit("_", 1)[0] + "_story.jpg"
        try:
            tall(docs / (p.get("clean") or p["images"][0]), docs / rel); p["story"] = rel
        except Exception as e:
            log.warning("story picture for %s not made: %s", p["id"], e)

def _send(cfg, p, base, as_reel, session=None):
    video = bool(p.get("reel")) and as_reel
    url = base + (p["reel"] if video else p.get("story") or p["images"][0])
    if cfg["stories"].get("via_make"):
        w = WebhookPoster(cfg, session)
        wait_live([url], w.s)
        r = w.s.post(w.url, json={"id": p["id"], "media_type": "STORIES", "image_count": 0, "video_url": url if video else "", "image_url": "" if video else url,
                                  "story_kind": "video" if video else "image", "trial": "no"}, timeout=60)
        if r.status_code >= 300:
            raise IGError(f"webhook {r.status_code}")
        return "webhook"
    ig = IG(cfg, session)
    wait_live([url], ig.s)
    cid = ig._call("POST", f"{ig.user}/media", media_type="STORIES", **({"video_url": url} if video else {"image_url": url}))["id"]
    ig.wait(cid, tries=60, pause=5)
    return ig.publish(cid)

def story_due(cfg, now, posts, decisions, pub, base, session=None, dry_run=False):
    """Never raises. -> log lines"""
    sc = cfg.get("stories") or {}; out = []
    if not sc.get("enabled"):
        return out
    ig = IG(cfg, session)
    if not sc.get("via_make") and not (ig.user and ig.token) and not dry_run:
        return out
    try: done = json.loads(FILE.read_text())
    except FileNotFoundError: done = {}
    except ValueError: return ["stories: docs/stories.json cannot be read, so no Story was sent"]
    today = sum(1 for v in done.values() if v.get("status") in ("posted", "unsure") and v["at"][:10] == str(now.date()))
    since = now - dt.timedelta(hours=sc.get("max_age_hours", 3))
    for p in sorted(posts, key=lambda x: x["slot"]):
        v = pub.get(p["id"], {}); d = decisions.get(p["id"]) or {}; e = done.get(p["id"], {})
        if v.get("status") != "published" or not v.get("at") or dt.datetime.fromisoformat(v["at"]) < since or d.get("decision") != "approve":
            continue
        if e.get("status") in ("posted", "unsure") or e.get("tries", 0) >= 3 or today >= sc.get("per_day", 10):
            continue
        as_reel = d.get("as", "reel") != "carousel"
        if dry_run:
            out.append(f"DRY RUN would add {p['id']} to the Story"); continue
        def note(**k):
            done[p["id"]] = dict(at=now.isoformat(), **k); FILE.parent.mkdir(parents=True, exist_ok=True); FILE.write_text(json.dumps(done, indent=1))
        note(status="unsure", note="sending")
        try:
            note(status="posted", media_id=_send(cfg, p, base, as_reel, session)); today += 1
            out.append(f"Story posted: {p['id']}")
        except IGError as ex:                       # Instagram said no: safe to try again
            note(status="failed", tries=e.get("tries", 0) + 1, note=str(ex)[:200])
            out.append(f"ERROR Story {p['id']}: {ex}")
            if "OAuth" in str(ex) or "token" in str(ex).lower():
                break                               # the token does not work: no point in trying the others now
        except Exception as ex:
            note(status="unsure", note=type(ex).__name__); out.append(f"CHECK Story {p['id']}: no clear answer, not sent again ({type(ex).__name__})")
    return out
