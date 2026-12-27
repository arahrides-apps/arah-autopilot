"""Publishes approved posts through the Instagram API (official, free). Instagram has no 'schedule' field for API posts,
so this runs every few minutes from GitHub Actions and posts whatever is approved and due."""
import os, time, json, datetime as dt, logging
import requests
from . import queue as Q
from .config import now as now_fn, tz, media_base

log = logging.getLogger("instagram")

class IGError(Exception):
    pass

def facebook_token(token):
    """Tokens made on Meta's "Unified login" page start with EA and only work at graph.facebook.com."""
    return (token or "").startswith("EA")

def api_host(cfg, token):
    return "https://graph.facebook.com" if facebook_token(token) else cfg["instagram"]["api_host"]

class IG:
    def __init__(self, cfg, session=None):
        c = cfg["instagram"]
        self.user = os.environ.get(c["user_id_env"], "")
        self.token = os.environ.get(c["token_env"], "")
        self.base = f"{api_host(cfg, self.token)}/{c['api_version']}"
        self.s = session or requests.Session()
    def _call(self, method, path, **params):
        params["access_token"] = self.token
        r = self.s.request(method, f"{self.base}/{path}", data=params if method == "POST" else None,
                           params=params if method == "GET" else None, timeout=60)
        try:
            j = r.json()
        except Exception:
            raise IGError(f"{r.status_code} {r.text[:200]}")
        if r.status_code >= 400 or "error" in j:
            raise IGError(json.dumps(j.get("error", j))[:300])
        return j
    def container(self, image_url, caption=None, alt=None, carousel_item=False):
        p = {"image_url": image_url}
        if carousel_item:
            p["is_carousel_item"] = "true"
        else:
            p["caption"] = caption
        if alt:
            p["alt_text"] = alt[:1000]
        return self._call("POST", f"{self.user}/media", **p)["id"]
    def post_reel(self, video_url, caption, meta=None):
        extra = {}
        if (meta or {}).get("_trial"):                 # a trial reel: shown to people who do not follow us first (Instagram API, since Dec 2025)
            extra["trial_params"] = json.dumps({"graduation_strategy": meta["_trial"]})
        cid = self._call("POST", f"{self.user}/media", media_type="REELS", video_url=video_url, caption=caption, share_to_feed="true", **extra)["id"]
        self.wait(cid, tries=60, pause=5)
        mid = self.publish(cid)
        return mid, self.permalink(mid)
    def carousel(self, children, caption):
        return self._call("POST", f"{self.user}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)["id"]
    def wait(self, cid, tries=30, pause=4):
        for _ in range(tries):
            st = self._call("GET", cid, fields="status_code").get("status_code")
            if st == "FINISHED":
                return
            if st in ("ERROR", "EXPIRED"):
                raise IGError("container " + st)
            time.sleep(pause)
        raise IGError("container not ready in time")
    def publish(self, cid):
        return self._call("POST", f"{self.user}/media_publish", creation_id=cid)["id"]
    def permalink(self, mid):
        try:
            return self._call("GET", mid, fields="permalink").get("permalink", "")
        except IGError:
            return ""
    def post(self, urls, caption, alt=None, meta=None):
        if getattr(self, "check_live", True):
            wait_live(urls)
        if len(urls) == 1:
            cid = self.container(urls[0], caption, alt)
        else:
            kids = []
            for u in urls:
                k = self.container(u, carousel_item=True); self.wait(k); kids.append(k)
            cid = self.carousel(kids, caption)
        self.wait(cid)
        mid = self.publish(cid)
        return mid, self.permalink(mid)

def wait_live(urls, session=None, tries=24, pause=10):
    """Instagram fetches each picture from its web address. Right after a post is approved the site (GitHub Pages) can still be
    publishing the pictures, and Instagram then says 'Only photo or video can be accepted as media type'. So check every picture
    is really there (HTTP 200 and an image) before handing the post over; if not yet, wait, and in the end let the post retry later."""
    s = session or requests.Session()
    for u in urls:
        for n in range(tries):
            try:
                r = s.get(u, timeout=20, stream=True)
                ct = r.headers.get("content-type", "").lower()
                ok = r.status_code == 200 and (ct.startswith("image/") or ct.startswith("video/") or (u.lower().split("?")[0].endswith(".mp4") and ct.startswith(("application/octet-stream", "binary/"))))
                r.close()
            except requests.RequestException:
                ok = False
            if ok:
                break
            if n == tries - 1:
                raise IGError("picture not online yet, will retry: " + u)
            time.sleep(pause)

class WebhookPoster:
    """No Meta developer account needed: hands each due post to a no-code tool (Make.com, n8n, Zapier...) that already
    holds an approved Instagram connection. Set the secret POST_WEBHOOK_URL to switch this on."""
    def __init__(self, cfg, session=None):
        self.url = os.environ.get("POST_WEBHOOK_URL", ""); self.s = session or requests.Session()
    def post(self, urls, caption, alt=None, meta=None):
        if getattr(self, "check_live", True):
            wait_live(urls, self.s)
        body = {"id": (meta or {}).get("id", ""), "slot": (meta or {}).get("slot", ""), "caption": caption, "alt": alt or "",
                "image_count": len(urls), "image_urls": urls,
                "location_name": (meta or {}).get("location", {}).get("name", ""), "location_id": (meta or {}).get("location", {}).get("id", "")}
        for i, u in enumerate(urls, 1):
            body[f"image_url_{i}"] = u
        r = self.s.post(self.url, json=body, timeout=60)
        if r.status_code >= 300:
            raise IGError(f"webhook {r.status_code} {r.text[:150]}")
        return "webhook", ""
    def post_reel(self, video_url, caption, meta=None):
        """Same webhook, with media_type REELS and a video_url. The Make scenario needs a Router: media_type = REELS goes to 'Create a Reel'."""
        if getattr(self, "check_live", True):
            wait_live([video_url], self.s)
        body = {"id": (meta or {}).get("id", ""), "slot": (meta or {}).get("slot", ""), "caption": caption, "media_type": "REELS", "video_url": video_url, "image_count": 0,
                "location_name": (meta or {}).get("location", {}).get("name", ""), "location_id": (meta or {}).get("location", {}).get("id", ""),
                # trial reel fields: in Make, a Router path "trial = yes" sends them with the Instagram 'Make an API call' module
                "trial": "yes" if (meta or {}).get("_trial") else "no", "trial_graduation_strategy": (meta or {}).get("_trial") or "",
                "trial_params": json.dumps({"graduation_strategy": meta["_trial"]}) if (meta or {}).get("_trial") else ""}
        r = self.s.post(self.url, json=body, timeout=60)
        if r.status_code >= 300:
            raise IGError(f"webhook {r.status_code} {r.text[:150]}")
        return "webhook", ""

def trial_mode(cfg, p, pub, now):
    """'SS_PERFORMANCE' / 'MANUAL' when this Reel goes out as a trial reel, else None.
    Trial reels are shown to people who do not follow us first; with SS_PERFORMANCE Instagram shares a good one with our
    followers by itself. Sale posts (car deals, deposits, promo) stay normal Reels so followers see them. Instagram allows
    240 trial reels in 30 days, so we stop a little before that."""
    tc = cfg.get("trial_reels", {})
    if not tc.get("enabled") or p.get("promo") or p.get("type") in tc.get("skip_types", []):
        return None
    if p.get("trial") is False or p.get("trial_reel") is False:
        return None
    if len(_trial_log(now)) >= tc.get("max_30_days", 230):
        return None
    return tc.get("strategy", "SS_PERFORMANCE")

def _trial_log(now, add=False):
    """Times of the trial reels posted in the last 30 days (data/trial_reels.json)."""
    from .config import ROOT
    f = ROOT / "data" / "trial_reels.json"
    try:
        log_ = json.loads(f.read_text())
    except Exception:
        log_ = []
    log_ = [t for t in log_ if dt.datetime.fromisoformat(t) > now - dt.timedelta(days=30)]
    if add:
        log_.append(now.isoformat()); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(log_))
    return log_

def get_poster(cfg):
    if os.environ.get("POST_WEBHOOK_URL"):
        return WebhookPoster(cfg)
    ig = IG(cfg)
    return ig if (ig.user and ig.token) else None

def refresh_token(cfg):
    c = cfg["instagram"]
    r = requests.get(f"{c['api_host']}/refresh_access_token", params={"grant_type": "ig_refresh_token", "access_token": os.environ[c["token_env"]]}, timeout=30)
    j = r.json()
    if r.status_code >= 400 or "access_token" not in j:
        raise IGError(json.dumps(j)[:300])
    return j["access_token"], j.get("expires_in")

def due_posts(cfg, now, posts, decisions, pub):
    """Yield (post, caption) for approved, due, unpublished posts inside the grace window, oldest first. Also reports what was skipped."""
    grace = dt.timedelta(hours=cfg["publish_grace_hours"]); out = []; skipped = []
    from .footage import theme_of                 # a video idea already posted in the last 90 days is not posted again, even when approved
    shown = {}
    for q in posts:
        if q.get("footage") and pub.get(q["id"], {}).get("status") == "published" and q["date"] >= str(now.date() - dt.timedelta(days=90)):
            shown.setdefault(theme_of(q["footage"]), q["date"])
    for p in sorted(posts, key=lambda x: x["slot"]):
        d = decisions.get(p["id"])
        st = pub.get(p["id"], {}).get("status")
        if st == "published":
            continue
        if st in ("skipped", "rejected") and not (d and d["decision"] == "approve"):
            continue                     # still not approved; an approval given later (you changed your mind) is honoured below
        slot = dt.datetime.fromisoformat(p["slot"])
        if slot > now:
            continue
        late_ok = cfg.get("late_same_day", True) and slot.date() == now.date()      # today's posts whose time passed can still go out once you approve them
        if now - slot > grace and not late_ok:
            skipped.append((p["id"], "rejected" if d and d["decision"] == "reject" else "skipped", "not approved in time" if not (d and d["decision"] == "approve") else "missed its window"))
            continue
        if not d or d["decision"] != "approve":
            continue
        if p.get("footage") and theme_of(p["footage"]) in shown:
            if st != "skipped":
                skipped.append((p["id"], "skipped", f"repeat: this video was already posted on {shown[theme_of(p['footage'])]}"))
            continue
        if p.get("footage"): shown[theme_of(p["footage"])] = p["date"]
        out.append((p, d.get("caption") or p["caption"]))
    # late posts go out one at a time, at least 30 minutes apart, so the feed is not flooded
    gap = dt.timedelta(minutes=cfg.get("late_gap_minutes", 30))
    last = max([dt.datetime.fromisoformat(v["at"]) for v in pub.values() if v.get("status") == "published" and v.get("at")] or [now - 2 * gap])
    kept, late_sent = [], False
    for p, c in out:
        is_late = now - dt.datetime.fromisoformat(p["slot"]) > dt.timedelta(minutes=45)
        if is_late and (late_sent or now - last < gap):
            continue
        late_sent = late_sent or is_late
        kept.append((p, c))
    return kept, skipped

def publish_due(cfg, ig=None, dry_run=False, max_posts=None, spacing=True):
    now = now_fn(cfg); posts = Q.all_posts(); dec = Q.decisions(); pub = Q.published()
    if not spacing and not dry_run:        # catch-up: posts that failed while Make was down get a fresh start
        for pid in [k for k, v in pub.items() if v.get("status") in ("failed", "retrying")]:
            pub.pop(pid)
    due, skipped = due_posts(cfg, now, posts, dec, pub)
    log_ = []
    for pid, st, why in skipped:
        pub[pid] = {"status": st, "at": now.isoformat(), "note": why}; log_.append(f"{st}: {pid} ({why})")
    cap = min(cfg.get("max_published_per_day", cfg["posts_per_day"]), cfg["max_posts_per_day_hard_cap"])
    today = str(now.date())
    count = sum(1 for v in pub.values() if v["status"] == "published" and v.get("at", "")[:10] == today)
    pubs = [dt.datetime.fromisoformat(v['at']) for v in pub.values() if v['status'] == 'published']
    last = max(pubs) if pubs else None
    gap = dt.timedelta(minutes=cfg.get("min_gap_minutes", 20))
    max_posts = max_posts if max_posts is not None else cfg.get("max_posts_per_run", 1)
    base = media_base(cfg); n = 0
    for p, cap_txt in due:
        if n >= max_posts:
            break
        if count >= cap:
            log_.append(f"daily cap {cap} reached, holding {p['id']}"); break
        if spacing and last and now - last < gap and not dry_run:
            log_.append(f"spacing posts out, holding {p['id']}"); break
        tries = pub.get(p["id"], {}).get("tries", 0)
        if tries >= 3:
            pub[p["id"]] = {"status": "failed", "at": now.isoformat(), "note": pub[p["id"]].get("note", ""), "tries": tries}; continue
        urls = [base + i for i in p["images"]]
        try:
            if dry_run:
                log_.append(f"DRY RUN would post {p['id']} ({len(urls)} image(s))"); n += 1; continue
            as_ = (dec.get(p["id"]) or {}).get("as", "reel")
            if p.get("reel") and as_ != "carousel" and tries < 2 and cfg.get("reels", {}).get("publish_as_reel", False) and hasattr(ig, "post_reel"):
                trial = trial_mode(cfg, p, pub, now)
                meta = dict(p, _trial=trial) if trial else p
                poster = ig; mid = None; tried_trial = False
                from . import social as _S
                if trial and isinstance(ig, WebhookPoster) and cfg.get("social", {}).get("enabled") and _S._key():
                    tried_trial = True                   # Make cannot post trial reels; Buffer can
                    try:
                        if getattr(ig, "check_live", True):
                            wait_live([base + p["reel"]], ig.s)
                        bid, state = _S.trial_reel(base + p["reel"], cap_txt, trial)
                        mid, link = "buffer:" + bid, ""
                        if state != "sent":
                            log_.append(f"CHECK trial reel {p['id']}: Buffer has it but had not confirmed it yet")
                    except _S.SocialError as e:          # it did not go out: post it the normal way instead
                        log_.append(f"trial reel through Buffer failed ({str(e)[:120]}); posting it as a normal Reel")
                        meta, trial = p, None
                    except _S.Unsure as e:               # it may be out: never send it twice
                        mid, link = "buffer:unsure", ""
                        log_.append(f"CHECK trial reel {p['id']}: no clear answer from Buffer, not sent again ({e})")
                if trial and not tried_trial and isinstance(ig, WebhookPoster) and cfg.get("trial_reels", {}).get("direct_api", True):
                    direct = IG(cfg)                     # trial reels go straight through the Instagram API when its token is set
                    if direct.user and direct.token:
                        poster = direct
                if mid is None:
                    try:
                        mid, link = poster.post_reel(base + p["reel"], cap_txt, meta=meta)
                    except IGError as e:
                        if poster is ig:
                            raise
                        log_.append(f"trial reel through the Instagram API failed ({str(e)[:120]}); sent through Make instead")
                        mid, link = ig.post_reel(base + p["reel"], cap_txt, meta=meta)
                if trial:
                    _trial_log(now, add=True)
            else:
                mid, link = ig.post(urls, cap_txt, p.get("alt"), meta=p)
            pub[p["id"]] = {"status": "published", "at": now.isoformat(), "media_id": mid, "permalink": link}
            log_.append(f"published {p['id']} {link}"); count += 1; n += 1; last = now
        except IGError as e:
            pub[p["id"]] = {"status": "retrying", "at": now.isoformat(), "note": str(e)[:300], "tries": tries + 1}
            log_.append(f"ERROR {p['id']}: {e}")
            break
    if not dry_run:
        Q.save_published(pub)
    return log_
