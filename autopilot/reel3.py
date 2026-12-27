"""Reel templates that look nothing like each other. Each one is a small animated scene drawn frame by frame in the headless Chrome
the posts are already rendered with (autopilot/reel3.html), then encoded with ffmpeg. Free, no outside service.

  map    the island zooms in, a car drives the route and every pin bursts open into the place
  words  one giant action word at a time, the place seen through the letters, then the camera flies through them
  scrap  photos dropped and taped on a scrapbook page with stickers (trending December 2026)
  chat   a booking chat with Winston plays out over the car
  game   the trip as a video-game mission that ends on MISSION COMPLETE (trending December 2026)
  search the question is typed into a search bar, the answers scroll up full screen
  swipe  a deck of photo cards, each stamped and flicked away

make() picks the template: only those the post has the photos and words for, and of these the one that was used longest ago, never the
same as the Reel before it. All cuts sit on the 120 BPM grid of the music. render() returns the sound effects with their times; music.lay() mixes them in."""
import base64, html as H, json, logging, os, re, subprocess
from pathlib import Path

HTML = Path(__file__).with_name("reel3.html")
FPS = 30
log = logging.getLogger("reel3")

def _img(path, side=2300):
    """A photo as a data address, small enough to draw quickly and large enough to stay sharp when zoomed."""
    import cv2
    im = cv2.imread(str(path)); h, w = im.shape[:2]; k = side / max(h, w)
    if k < 1: im = cv2.resize(im, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
    return "data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", im, [1, 92])[1]).decode()

def render(spec, photos, out, stills=None):
    """spec: the template's words and picture names; photos: {name: file}. -> (seconds, sound effects). stills: times -> only those frames, as jpgs"""
    from .render import page
    from .config import ROOT
    out = Path(out); d = dict(spec, img={k: _img(v) for k, v in photos.items()})
    if d["format"] == "map" and "coast" not in d:
        d["coast"] = json.loads((ROOT / "content" / "jamaica_outline.json").read_text())
    pg = page(1080, 1920)
    try:
        pg.goto(HTML.as_uri()); r = pg.evaluate("d => load(d)", d)
        if stills:
            for t in stills:
                Path(f"{out.with_suffix('')}_{t:05.2f}.jpg").write_bytes(base64.b64decode(pg.evaluate("t => frame(t)", t)))
            return r["dur"], r["sfx"]
        n = round(r["dur"] * FPS)
        ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-r", str(FPS), "-i", "-", "-vf", "scale=out_range=tv:out_color_matrix=bt709,format=yuv420p", "-color_range", "tv",
                               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", "9M", "-bufsize", "12M", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
        try:
            for i in range(n):
                ff.stdin.write(base64.b64decode(pg.evaluate("t => frame(t)", i / FPS)))
        finally:
            ff.stdin.close()
        if ff.wait(timeout=300):
            raise RuntimeError("the Reel could not be encoded")
        return r["dur"], r["sfx"]
    finally:
        pg.close()


# ---------------------------------------------------------------- from a post to a template
PIN = {  # where the pins go on the map (lon, lat)
    "norman manley": (-76.7875, 17.9357), "sangster": (-77.9134, 18.5037), "ian fleming": (-76.9690, 18.4042), "devon house": (-76.7906, 18.0190), "port royal": (-76.8410, 17.9368),
    "bob marley museum": (-76.7797, 18.0196), "emancipation park": (-76.7872, 18.0051), "lime cay": (-76.8190, 17.9170), "blue mountain": (-76.6300, 18.0500), "holland bamboo": (-77.7700, 18.0600),
    "ys falls": (-77.8110, 18.1460), "treasure beach": (-77.7640, 17.8880), "black river": (-77.8487, 18.0264), "lovers' leap": (-77.6600, 17.8670), "lovers leap": (-77.6600, 17.8670), "mandeville": (-77.5071, 18.0417),
    "dunn's river": (-77.1370, 18.4149), "blue hole": (-77.0330, 18.3850), "fern gully": (-77.0970, 18.3900), "ocho rios": (-77.1030, 18.4075), "runaway bay": (-77.3300, 18.4600), "discovery bay": (-77.4000, 18.4650),
    "falmouth": (-77.6559, 18.4936), "martha brae": (-77.6600, 18.4620), "rose hall": (-77.8200, 18.5170), "doctor's cave": (-77.9290, 18.4870), "hip strip": (-77.9280, 18.4850), "montego bay": (-77.9188, 18.4712),
    "mayfield falls": (-78.1250, 18.3560), "seven mile beach": (-78.3370, 18.3035), "rick's cafe": (-78.3660, 18.2470), "negril": (-78.3473, 18.2683), "frenchman's cove": (-76.4040, 18.1772), "blue lagoon": (-76.3868, 18.1712),
    "boston bay": (-76.3450, 18.1530), "reach falls": (-76.3080, 18.0373), "rio grande": (-76.4800, 18.1700), "winnifred": (-76.3700, 18.1650), "port antonio": (-76.4502, 18.1757), "kingston": (-76.7900, 17.9950)}
VERBS = ("swim raft climb drive eat dive cruise explore hike sail dance sip taste book ride float splash relax land pack park stop walk plan jump rest wander fly chill".split())
SMALL = ("the a an your to at on in of and for with up our my".split())
LABEL = {"map": "map route", "words": "giant words", "scrap": "scrapbook", "chat": "Winston chat", "game": "game mission", "search": "search bar", "swipe": "swipe deck"}

def scenes(pages):
    """The finished slides -> [{h, b, path, cta}]: which photo is behind which words. (html, height) pairs in."""
    from urllib.parse import unquote
    text = lambda x: re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
    out = []
    for page, _h in pages:
        im = [unquote(x) for x in re.findall(r'<img[^>]*src="file://([^"]+)"', page) if "logo" not in x.lower()]
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S); rest = page[h1.end():] if h1 else ""
        body = next((t for t in (text(x) for x in re.findall(r"<div[^>]*>([^<]+)</div>", rest)) if len(t) > 3 and not t.lower().startswith("book now")), "")
        out.append({"h": re.sub(r" ([.,!?])", r"\1", text(h1.group(1))) if h1 else "", "b": body, "path": im[0] if im else None, "cta": "Book now:" in page})
    return out

def _plain(t, n=60):
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", str(t or "")); t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:")

def _where(t):
    t = t.lower().replace("\u2019", "'")
    return next(((k, PIN[k]) for k in sorted(PIN, key=len, reverse=True) if k in t), None)

def _title(k):
    return {"norman manley": "Norman Manley", "sangster": "Sangster MBJ"}.get(k) or re.sub(r"\b([a-z])(?=[a-z']*)", lambda m: m[1].upper(), k).replace("'S", "'s").replace("Ys ", "YS ")

DULL = set("""some what will when where this that these those have does just from more most best like into them they it's its who why how the and for your with you are was can our out any one two not don't than then there here
    every each over under only also very much many need want make made know says said easier waiting first last next real same other about after before again still between while without during""".split())

def _short(t, n):
    """The first sentence, or part of one, that fits in n letters. Never cut in the middle of a thought: '' when nothing fits."""
    t = _plain(t, 999).replace("Swipe \u2192", "").replace("\u2192", "").strip()
    if re.fullmatch(r"(?i)swipe.*", t): return ""
    first = re.split(r"(?<!\bSt\.)(?<!\bMt\.)(?<=[.!?])\s", t)[0]
    if len(first) <= n: return first.strip()
    for rx in (r"[;:\u2014]\s", r",\s", r"\s(?=and |or |so |but |then )"):
        c = re.split(rx, first)[0].strip(" ,;:")
        if 12 <= len(c) <= n and not c.lower().startswith(("if ", "when ", "from ", "with ")): return c
    return ""

def _head(s):
    """A slide's own heading without 'Step 1:' and the full stop; a bare label ('Where it is') becomes what the slide says"""
    h = re.sub(r"^(step|stop|day)?\s*\d+\s*[:.)]\s*", "", _plain(s["h"], 60), flags=re.I).strip(" .")
    if h.lower() in ("where it is", "why go", "getting there", "the plan", "good to know", "who it's for", "the price", "the deposit"): return _short(s["b"], 34).strip(".") or h
    return h[:1].upper() + h[1:]

def _word(sc, used, cover=False):
    """-> (GIANT WORD, the line under it) for a slide, or None when no single word carries it"""
    h = _head(sc); ws = re.findall(r"[A-Za-z']+", h)
    if not ws: return None
    line = h if len(h) <= 44 else _short(h, 44)
    if not line: return None
    if not cover:
        v = ws[0].lower()
        if v in VERBS and v not in used: return ws[0].upper(), _short(sc["b"], 44).strip(".") or line
        p = _where(h)
        if p and len(p[0]) <= 9 and p[0] not in used: return p[0].upper(), line
        return None
    k = [w for w in ws if 3 < len(w) < 9 and w.lower() not in DULL and w.lower() not in used]
    v = [w for w in k if w.lower() in VERBS]
    return ((v or k[::-1])[0].upper(), line) if k else None

def _got(t):
    t = t.lower()
    for rx, g in ((r"pick (it|up)|your car|keys|collect", "KEYS IN HAND"), (r"bag|luggage|pack", "BAGS LOADED"), (r"beach|sand|swim|sea|cove", "TOES IN SAND"), (r"fall|river|raft", "SOAKED"), (r"eat|jerk|food|lunch|dinner|ice cream|patty", "BELLY FULL"),
                  (r"road|drive|route", "ROAD UNLOCKED"), (r"book|price|date|plan", "PLAN READY"), (r"crew|seat|friends|family|people", "CREW ON BOARD")):
        if re.search(rx, t): return g
    return "DONE"

def _stick(t, place):
    t = t.lower()
    a = "heart" if re.search(r"you, me|couple|love|honeymoon|date|two", t) else "wave" if re.search(r"beach|sea|river|fall|swim|cove|raft|lagoon", t) else "sun" if re.search(r"sun|morning|day", t) else "palm"
    return [a, _title(place).upper() if place and len(place) < 15 else "ROAD TRIP"]

TRIP = ("moment", "spotlight", "story", "journey", "event", "eat", "guide", "tip", "launch", "chat")
STAMPS = ("YES", "SAVED", "LOVE IT", "YES", "SAVED")

def options(p, sc):
    """Every template this post has the photos and words for -> {name: (spec, photos)}"""
    cover = sc[0] if sc and sc[0]["path"] and sc[0]["h"] else None
    if not cover: return {}
    inner = [s for s in sc[1:] if s["path"] and not s["cta"] and s["h"] and "know the price" not in s["h"].lower()]; hook = _plain(p.get("hook_line") or cover["h"], 60).strip(" ."); text = p.get("copy_text") or ""; out = {}
    end = "Choose the car you want to drive."; whole = " ".join(s["h"] + " " + s["b"] for s in [cover] + inner); typ = p.get("type")
    m = re.match(r"(.{2,40}?) from US\$([\d,]+) a day", _plain(text.split("\n")[0], 90)); dep = re.search(r"[Dd]eposits?(?: from|:)? US\$([\d,]+)", text)
    pics = {"bg": cover["path"], "car": (inner[0] if inner else cover)["path"], "c2": (inner[1] if len(inner) > 1 else cover)["path"], "c3": (inner[2] if len(inner) > 2 else cover)["path"]}
    if typ in ("deal", "car_hero") and len({s["path"] for s in [cover] + inner}) < 2: return {}      # the same picture in every scene is no Reel
    three = len({cover["path"], pics["car"], pics["c2"]}) == 3
    if typ in ("deal", "car_hero") and m:                     # a car with a price: every figure comes from the post itself
        n, pr = m[1].strip(), m[2]; many = bool(re.search(r"(?i)\b(suvs|cars|sedans|vans|minibuses|7-seaters|hatchbacks|trucks|pickups)$", n)); d = dep and f"{int(dep[1].replace(',', '')):,}"
        low = n if re.match(r"SUV", n) else n[0].lower() + n[1:]; back_ = "Refundable, under the rental terms"
        chat = [dict(me=1, t=f"What do your {low} cost?" if many else f"How much is the {n}?"), dict(img="car", t=f"From US${pr} a day")]
        if d: chat += [dict(me=1, t="And the deposit?"), dict(t=f"{'From ' if many else ''}US${d}. You get it back after the rental, under the rental terms.")]
        chat += [dict(me=1, t="How do I book?"), dict(t="Send me your dates and pickup spot. I will get your quote.")]
        out["chat"] = (dict(format="chat", hook=[f"{n} from US${pr} a day"], bg="bg", chat=chat, end=end), pics)
        if not d or not three: return out                     # the other templates need three different pictures
        w = next((x for x in n.split()[::-1] if len(x) > 2 and x.lower() not in ("series", "class", "axio", "hybrid", "sport")), n)
        out["words"] = (dict(format="words", end="Go at your own pace.", words=[dict(w=w.upper(), sub=f"{n} in Jamaica", img="bg", top="YOUR RIDE?"), dict(w=f"US${pr}", sub=f"US${pr} a day to start", img="car", top="FROM"), dict(w=f"US${d}", sub=back_.replace(",", ""), img="c2", top="DEPOSITS FROM" if many else "DEPOSIT")]), pics)
        out["game"] = (dict(format="game", mission=f"Find {low}" if many else f"Find a {n}" if n[0].lower() not in "aeio" else f"Find an {n}", hud="PLAN", hookimg="bg", reward="READY TO BOOK", end="Ready, player one?",
                            steps=[dict(img="car", goal="Check the daily price", got=f"FROM US${pr} A DAY"), dict(img="c2", goal="Check the deposit", got=f"{'FROM ' if many else ''}US${d}"), dict(img="c3", goal="Send Winston your dates", got="QUOTE ON ITS WAY")]), pics)
        out["search"] = (dict(format="search", hook=f"{n} rental in Jamaica" if not many else f"{n} for rent in Jamaica", hookimg="bg", end=end, steps=[dict(img="car", title=f"From US${pr} a day", sub=n), dict(img="c2", title=f"US${d} deposit" if not many else f"Deposits from US${d}", sub=back_), dict(img="c3", title="Send your dates", sub="Winston gets your quote on WhatsApp")]), pics)
        out["swipe"] = (dict(format="swipe", end=end, steps=[dict(img="bg", title=n, sub="Your ride in Jamaica?", stamp="YES"), dict(img="car", title=f"From US${pr} a day", sub="Unlimited mileage" if "nlimited mileage" in text else "", stamp="YES"), dict(img="c2", title=f"US${d} deposit" if not many else f"Deposits from US${d}", sub=back_, stamp="YES")]), pics)
        return out
    # map: at least two real places, each named in its own heading (or the only place in its text), with its own photo
    st, seen = [], set()
    for s in inner:
        w = _where(s["h"]); b = [k for k in PIN if k in s["b"].lower().replace("\u2019", "'")]
        if not w and typ in ("journey", "story") and len(b) == 1: w = (b[0], PIN[b[0]])
        if w and w[0] not in seen: seen.add(w[0]); st.append((s, w))
    if len(st) >= 2:
        st = st[:4]; region = _where(hook); big = _title(region[0]).upper() if region else "JAMAICA"
        rest = _short(re.sub(re.escape(region[0]), "", hook, flags=re.I).strip(" .,:!"), 24) if region and hook.lower().endswith(region[0]) else ""
        out["map"] = (dict(format="map", hook=[re.sub(r"(?i)\s(in|to|at|for|of|around)$", lambda x: x[0], rest) or "Your route:", big, f"{len(st)} stops. One car."], hookimg="cover", end=end,
                           stops=[dict(name=_title(w[0]), ll=list(w[1]), img=f"s{i}", title=_head(s), sub=_short(s["b"], 40)) for i, (s, w) in enumerate(st)]),
                      dict({"cover": cover["path"]}, **{f"s{i}": s["path"] for i, (s, _w) in enumerate(st)}))
    # words
    used, ws, ph = set(), [], {}
    for i, s in enumerate([dict(cover, h=hook)] + inner):
        w = _word(s, used, cover=i == 0)
        if i == 0 and not w: break
        if w and len(ws) < 4: used.add(w[0].lower()); ws.append(dict(w=w[0], sub=w[1], img=f"w{i}", top="" if i == 0 else _head(s).upper() if len(_head(s)) <= 30 and w[1].lower() != _head(s).lower() else "")); ph[f"w{i}"] = s["path"]
    if len(ws) >= 3: out["words"] = (dict(format="words", words=ws, end="Go at your own pace."), ph)
    got = [(s, _head(s)) for s in inner]; got = [(s, h) for s, h in got if h and len(h) <= 44]
    if len(got) < 2: return out
    # scrapbook: trip posts only
    if typ in TRIP and typ not in ("launch", "chat", "guide", "tip") and _where(whole) or re.search(r"(?i)beach|river|falls|sunset|cove|raft", whole) and typ not in ("launch", "chat", "deposits", "trust"):
        pg = [(cover, _short(cover["b"], 30).strip(".") or "here we go")] + [x for x in got if x[1].lower() not in ("why go", "getting there", "where it is", "good to know", "the plan")][:3]; pl = _where(hook)
        out["scrap"] = (dict(format="scrap", title=hook, end="Your trip, your pace.", pages=[dict(img=f"p{i}", cap=h, st=_stick(s["h"] + " " + s["b"], (_where(s["h"]) or pl or [None])[0])) for i, (s, h) in enumerate(pg)]),
                        {f"p{i}": s["path"] for i, (s, _h) in enumerate(pg)}) if len(hook) <= 40 else None
        if not out["scrap"]: out.pop("scrap")
    # game: every step is something to do
    do = [(s, h) for s, h in got if re.match(r"[A-Za-z]+", h) and re.match(r"[A-Za-z]+", h)[0].lower() in VERBS + ["say", "get", "choose", "pay", "see", "find", "start", "bring", "meet", "ask", "check", "send", "tell", "go", "take", "try"]]
    if len(do) >= 2 and len(hook) <= 40 and typ not in ("deposits", "review"):
        out["game"] = (dict(format="game", mission=hook, hud="FUN", hookimg="cover", reward="+1 MEMORY UNLOCKED" if typ not in ("chat", "launch", "tip", "guide") else "TRIP READY", end="Ready, player one?", steps=[dict(img=f"g{i}", goal=h, got=_got(h + " " + s["b"])) for i, (s, h) in enumerate(do[:3])]),
                       dict({"cover": cover["path"]}, **{f"g{i}": s["path"] for i, (s, _h) in enumerate(do[:3])}))
    # these two work for any post with photos and headings
    four = got[:4]; ph = dict({"cover": cover["path"]}, **{f"q{i}": s["path"] for i, (s, _h) in enumerate(four)}); body = lambda s, h: "" if _short(s["b"], 78).lower().startswith(h.lower()) else _short(s["b"], 78)
    out["search"] = (dict(format="search", hook=hook, hookimg="cover", end=end, steps=[dict(img=f"q{i}", title=h, sub=body(s, h)) for i, (s, h) in enumerate(four)]), ph)
    out["swipe"] = (dict(format="swipe", end=end, steps=[dict(img="cover", title=hook, sub=_short(cover["b"], 60), stamp="YES")] + [dict(img=f"q{i}", title=h, sub=body(s, h), stamp=STAMPS[i + 1]) for i, (s, h) in enumerate(four[:3])]), ph)
    return out

MADE = {}                  # template -> last slot, for the Reels of this run

def choose(p, names):
    """The one used longest ago; never the same as the Reel just before or after this one."""
    from . import queue as Q
    last = dict(MADE); near = {}
    for q in Q.all_posts():
        if q.get("template") and q["id"] != p["id"]: last[q["template"]] = max(last.get(q["template"], ""), q["slot"]); near[q["slot"]] = q["template"]
    near.update({v: k for k, v in MADE.items()}); before = [near[s] for s in sorted(near) if s < p["slot"]][-1:]; after = [near[s] for s in sorted(near) if s > p["slot"]][:1]
    ok = [n for n in names if n not in before + after] or list(names)
    order = sorted(ok, key=lambda n: (last.get(n, ""), n))       # longest unused first
    try:                                                          # a style that does well may jump up to two places
        from . import learn
        import datetime as dt
        s = learn.scores("template", dt.datetime.now(dt.timezone.utc))
    except Exception:
        s = {}
    boost = lambda n: max(-1.0, min(2.5, (s.get(n, 1.0) - 1) * 2.5))
    return min(order, key=lambda n: (order.index(n) - boost(n), order.index(n)))

def _fonts():
    if os.environ.get("GITHUB_ACTIONS") == "true" and "Anton" not in subprocess.run(["fc-list"], capture_output=True, text=True).stdout:
        subprocess.run(["bash", "scripts/fonts.sh"], timeout=120)

def make(p, out):
    """The post's Reel with the best-suited template. -> True when it was made; False: the older photo Reel is used instead"""
    opts = options(p, [s for s in p.get("_scenes") or [] if not s["path"] or Path(s["path"]).exists()])
    if not opts: return False
    _fonts(); name = choose(p, opts); spec, photos = opts[name]
    secs, fx = render(spec, photos, out)
    MADE[name] = p["slot"]; p["template"] = name; p["sfx"] = fx; p["reel_kind"] = f"{LABEL[name]} template, {secs:.0f}s"
    return True
