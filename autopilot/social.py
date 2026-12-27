"""Shares every post that went out on Instagram with TikTok, X and the Instagram Story, through Buffer (free plan: 3 channels).

- Only posts you approved and that were already sent to Instagram are shared, within a few minutes of each other.
- Needs the secret BUFFER_API_KEY. Without it nothing happens, and Instagram posting is never affected by a problem here.
- What was shared is kept in docs/social.json. When Buffer's answer is lost (a timeout), the post is NOT sent again, so nothing posts twice.
- Facebook groups are not possible: Meta does not let tools post there.
"""
import datetime as dt, json, logging, os, re, time
import requests
from .config import ROOT

log = logging.getLogger("social")
API = "https://api.buffer.com"
FILE = ROOT / "docs" / "social.json"
LABEL = {"instagram": "Instagram Story", "tiktok": "TikTok", "twitter": "X", "facebook": "Facebook Page"}
MAX_IMAGES = {"instagram": 1, "twitter": 4, "facebook": 10, "tiktok": 35}
CLOSE = "Check availability and book at www.arahrides.com or with Winston on WhatsApp"


class SocialError(Exception):
    """Buffer said no: nothing was posted, so it is safe to try again."""

class Unsure(Exception):
    """No clear answer: the post may be live, so it must not be sent again."""


def _key():
    return (os.environ.get("BUFFER_API_KEY") or "").strip()

def call(query, variables=None, session=None):
    try:
        r = (session or requests).post(API, json={"query": query, "variables": variables or {}}, timeout=60,
                                       headers={"Authorization": "Bearer " + _key(), "Content-Type": "application/json"})
    except requests.ConnectTimeout as e:
        raise SocialError("could not reach Buffer") from e
    except requests.RequestException as e:
        raise Unsure(type(e).__name__) from e
    if r.status_code >= 500:
        raise Unsure(f"Buffer answered {r.status_code}")
    if r.status_code >= 400:
        raise SocialError(f"Buffer answered {r.status_code}: {r.text[:160]}")
    try:
        j = r.json()
    except ValueError as e:
        raise Unsure("unreadable answer") from e
    if j.get("errors"):
        raise SocialError("; ".join(str(e.get("message", e)) for e in j["errors"])[:200])
    return j.get("data") or {}

def channels(wanted, session=None):
    """-> {'tiktok': id, 'twitter': id, 'facebook': id} for the connected channels we want."""
    out = {}
    orgs = ((call("query { account { organizations { id name } } }", session=session).get("account") or {}).get("organizations")) or []
    for o in orgs:
        d = call("query C($o: OrganizationId!) { channels(input: { organizationId: $o }) { id name service } }", {"o": o["id"]}, session)
        for c in d.get("channels") or []:
            s = str(c.get("service", "")).lower()
            if s in wanted and s not in out:
                out[s] = c["id"]
    return out


def x_len(t):
    """Length the way X counts it: a link is 23, an emoji or other wide character 2."""
    urls = re.findall(r"(?:https?://)?(?:www\.)?[\w-]+\.(?:com|me)(?:/\S*)?", t)
    rest = t
    for u in urls:
        rest = rest.replace(u, "", 1)
    return 23 * len(urls) + sum(1 if ord(c) <= 0x10FF or 0x2000 <= ord(c) <= 0x201F else 2 for c in rest)

def _lead(p, caption):
    """The post's own words, without the standard booking block."""
    if p.get("copy_text") and caption == p.get("caption"):
        return p["copy_text"].strip()
    return "\n\n".join([x.strip() for x in caption.split("\n\n") if x.strip() and not x.strip().startswith("#")][:2])

def text_for(service, p, caption):
    tags = re.findall(r"#\w+", caption)
    if service == "facebook":
        return caption[:4900]
    if service == "instagram":
        return ""                              # a Story with words or a link is not posted automatically
    lead = _lead(p, caption)
    if service == "tiktok":
        return (lead[:1700] + "\n\n" + CLOSE + ": +1 201-371-3152\n\n" + " ".join(tags[:5])).strip()
    end = "\n\n" + CLOSE + "." + (("\n" + " ".join(tags[:2])) if tags else "")            # X
    if x_len(end) > 200:
        end = "\n\n" + CLOSE + "."
    if x_len(lead + end) > 275:
        words, cut = lead.split(" "), ""
        for w in words:
            if x_len((cut + " " + w).strip() + "\u2026" + end) > 275: break
            cut = (cut + " " + w).strip()
        lead = cut.rstrip(" ,.;:-\n") + "\u2026"
    return lead + end

def build(service, channel_id, p, caption, base, as_reel):
    if service == "instagram" and p.get("story") and not (as_reel and p.get("reel")):
        assets = [{"image": {"url": base + p["story"]}}]
    elif p.get("reel") and (as_reel or service == "instagram"):
        assets = [{"video": {"url": base + p["reel"]}}]
    else:
        assets = [{"image": {"url": base + i}} for i in p["images"][:MAX_IMAGES[service]]]
    inp = {"channelId": channel_id, "text": text_for(service, p, caption), "schedulingType": "automatic", "mode": "shareNow", "assets": assets}
    if service == "instagram":
        inp["metadata"] = {"instagram": {"type": "story", "shouldShareToFeed": False}}
    if service == "facebook":
        inp["metadata"] = {"facebook": {"type": "reel" if "video" in assets[0] else "post"}}
    return inp

CREATE = """mutation P($i: CreatePostInput!) { createPost(input: $i) {
  ... on PostActionSuccess { post { id } }
  ... on MutationError { message } } }"""

def send(inp, session=None):
    r = call(CREATE, {"i": inp}, session).get("createPost") or {}
    if (r.get("post") or {}).get("id"):
        return r["post"]["id"]
    if r.get("message"):
        raise SocialError(r["message"][:200])
    raise Unsure("no post id came back")


POST = "query P($i: PostInput!) { post(input: $i) { status } }"
TRIAL = {"SS_PERFORMANCE": "automatic", "MANUAL": "manual"}

def trial_reel(video_url, caption, strategy, session=None, tries=18, pause=10):
    """Sends a Reel to Instagram as a trial reel (shown to non-followers first). -> (buffer post id, 'sent' or 'pending').
    SocialError: it did not go out, safe to post it the normal way. Unsure: it may be out, never send it again."""
    ch = channels(["instagram"], session).get("instagram")
    if not ch:
        raise SocialError("Instagram is not connected in Buffer")
    pid = send({"channelId": ch, "text": caption, "schedulingType": "automatic", "mode": "shareNow", "assets": [{"video": {"url": video_url}}],
                "metadata": {"instagram": {"type": "reel", "shouldShareToFeed": True, "trialReelGraduationStrategy": TRIAL.get(strategy, "automatic")}}}, session)
    for _ in range(tries):                     # Buffer accepts first and posts after: wait to hear whether Instagram took it
        time.sleep(pause)
        try:
            st = str((call(POST, {"i": {"id": pid}}, session).get("post") or {}).get("status", "")).lower()
        except (SocialError, Unsure):
            continue
        if st == "sent":
            return pid, "sent"
        if st == "error":
            raise SocialError("Instagram did not accept the trial reel")
    return pid, "pending"


def _load():
    try: return json.loads(FILE.read_text())
    except FileNotFoundError: return {}

def _save(d):
    FILE.parent.mkdir(parents=True, exist_ok=True); FILE.write_text(json.dumps(d, indent=1))

def share_due(cfg, now, posts, decisions, pub, base, session=None, dry_run=False):
    """Shares what Instagram got in the last few hours. Never raises. -> log lines"""
    sc = cfg.get("social", {}); out = []
    if not sc.get("enabled") or (not _key() and not dry_run):
        return out
    try:
        done = _load()
    except ValueError:
        return ["social: docs/social.json cannot be read, so nothing was shared (avoids posting twice)"]
    want = [s for s in sc.get("channels", []) if s in LABEL]
    since = now - dt.timedelta(hours=sc.get("max_age_hours", 3)); ids = None
    for p in sorted(posts, key=lambda x: x["slot"]):
        v = pub.get(p["id"], {})
        if v.get("status") != "published" or not v.get("at") or dt.datetime.fromisoformat(v["at"]) < since:
            continue
        d = decisions.get(p["id"]) or {}
        if d.get("decision") != "approve":
            continue
        caption = d.get("caption") or p["caption"]
        as_reel = bool(p.get("reel")) and d.get("as", "reel") != "carousel" and cfg.get("reels", {}).get("publish_as_reel", False)
        for s in want:
            e = done.setdefault(p["id"], {}).get(s, {})
            if e.get("status") in ("shared", "unsure") or e.get("tries", 0) >= 3:
                continue
            if s == "instagram" and not p.get("story") and not p.get("reel"):
                continue                                  # drafted before Story pictures existed
            if dry_run:
                out.append(f"DRY RUN would share {p['id']} on {LABEL[s]}: {text_for(s, p, caption)[:90]!r}"); continue
            try:
                if ids is None:
                    ids = channels(want, session)
            except (SocialError, Unsure) as ex:
                return out + [f"social: Buffer is not reachable now ({ex})"]
            if s not in ids:
                out.append(f"social: {LABEL[s]} is not connected in Buffer"); continue
            stamp = now.isoformat()
            # noted before sending: if this run is stopped halfway, the post is not sent twice
            done[p["id"]][s] = {"status": "unsure", "at": stamp, "note": "sending"}; _save(done)
            try:
                done[p["id"]][s] = {"status": "shared", "at": stamp, "buffer_id": send(build(s, ids[s], p, caption, base, as_reel), session)}
                out.append(f"shared {p['id']} on {LABEL[s]}")
            except SocialError as ex:
                done[p["id"]][s] = {"status": "failed", "at": stamp, "tries": e.get("tries", 0) + 1, "note": str(ex)}
                out.append(f"ERROR {LABEL[s]} {p['id']}: {ex}")
            except Unsure as ex:
                done[p["id"]][s] = {"status": "unsure", "at": stamp, "note": str(ex)}
                out.append(f"CHECK {LABEL[s]} {p['id']}: no clear answer from Buffer, not sent again ({ex})")
            _save(done)
    return out
