"""Story carousels. Every carousel tells ONE story about ONE topic and ends with a reason to book:

    place / experience : hook > what you'll love > getting there by car > make a day of it > book
    trip (day plan)    : hook > stop 1 > stop 2 > stop 3 > how to get there and book
    car                : hook > choose your car > pick your route > pick it up > book
    qa / tip           : hook > the answer / the detail > what it means for your trip > how to book > book
    brand, chat, trust, moment, versus, list : each has its own short arc (see below)

The words come from content/stories.yaml and the bank, never from unrelated posts."""
import re
from string import capwords
from . import templates as T
from . import themes as TH
from .config import load_yaml

NAMES = {"ys falls": "YS Falls", "blue mountains": "Blue Mountains"}
GENERIC_TOKENS = {"falls", "beach", "river", "house", "port", "blue", "gardens", "cove", "mountain", "mountains", "avenue", "bay", "cave", "hole"}

PICKUPS = "Kingston, Norman Manley, Montego Bay offices, MBJ or OCJ."
BOOK3 = "Say Hi to Winston on WhatsApp. Get your quote. Book and pay by Stripe."
CLOSE_PLACE = [("Send this to who is coming with you.", "Save it for your trip, then choose the car you want to drive at arahrides.com. Winston can help on WhatsApp, 24/7."),
               ("Your {p} day starts with the keys.", "Choose the car you want to drive at arahrides.com or say Hi to Winston on WhatsApp. Save this post for your trip."),
               ("Ready to go to {p}?", "Choose your car at arahrides.com. No same-day bookings, so book at least a day ahead."),
               ("Do not just save it. Go.", "Choose the car you want to drive at arahrides.com. Winston can help on WhatsApp, 24/7.")]
CLOSE_THEME = [("Send this to who is coming with you.", "Save it for your trip, then choose the car you want to drive at arahrides.com. Winston can help on WhatsApp, 24/7."),
               ("Your road trip starts with the keys.", "Choose the car you want to drive at arahrides.com or say Hi to Winston on WhatsApp. Save this post for your trip."),
               ("Ready to hit the road?", "Choose your car at arahrides.com. No same-day bookings, so book at least a day ahead."),
               ("Do not just save it. Go.", "Choose the car you want to drive at arahrides.com. Winston can help on WhatsApp, 24/7.")]
CLOSE_GENERAL = [("Save this for your trip.", "Tap the bookmark so you can find it when you plan. Questions? Ask Winston on WhatsApp."),
                 ("Send this to your travel partner.", "Planning together? Share it, then choose your car at arahrides.com."),
                 ("Planning Jamaica?", "Tell Winston your dates and pickup spot on WhatsApp and get a quote."),
                 ("Tag who you are travelling with.", "Then choose the car you want to drive at arahrides.com.")]

def price_slide(b):
    """The 'what will it cost' slide. The figure comes from brand.price_from in config.yaml (taken from Winston's knowledge base);
    leave it blank to show no price. Nothing is invented."""
    pf = (b.cfg["brand"].get("price_from") or "").strip()
    if pf:
        return ("Know the price before you land.", f"{pf[0].upper() + pf[1:]}. Unlimited mileage included. Say Hi to Winston on WhatsApp for your quote, then book and pay online.")
    return ("Know the price before you land.", "Every car on arahrides.com shows its daily rate. Say Hi to Winston on WhatsApp for your quote in minutes, then pay online.")

_S = None
def stories():
    global _S
    if _S is None:
        _S = load_yaml("stories.yaml")
    return _S

def nice(key):
    return NAMES.get(key) or capwords(key)

def find_place(name):
    """The story entry for a place name: exact match, else the longest key inside the name, else the shortest key containing it."""
    P = stories()["places"]; n = (name or "").lower().strip()
    if n in P:
        return n, P[n]
    inside = sorted((k for k in P if k in n), key=len, reverse=True)
    if inside:
        return inside[0], P[inside[0]]
    around = sorted((k for k in P if n and n in k), key=len)
    if around:
        return around[0], P[around[0]]
    return None, None

def about_words(key):
    """Words that must appear in a photo's label for it to be a photo of this place."""
    toks = [t for t in re.findall(r"[a-z]+", key.replace("'s", "")) if len(t) > 3 and t not in GENERIC_TOKENS]
    if toks:
        w = toks[0]
        return [w[:-1] if w.endswith("s") and len(w) > 5 else w]
    return [key]

TYPE_THEMES = {"car_hero": ["road", "group", "couple", "family"], "qa": ["road", "food", "couple"], "tip": ["culture", "food", "family", "river"],
               "brand": ["group", "couple", "road", "family"], "chat": ["couple", "solo", "group"], "trust": ["family", "group", "couple"],
               "moment": ["group", "culture", "family"], "versus": ["road", "couple", "river"], "place": ["couple", "family", "group", "river"],
               "experience": ["food", "river", "group", "culture"]}

def _fits(post, ph, text):
    """Claude checks the photo against the slide's words. False only when Claude says it does not fit (no key or no answer: allowed)."""
    from . import vision as V
    want = f"what this caption describes: \"{text[:200]}\" (the same place, the same kind of people, the same food or activity it names; in Jamaica)"
    v = V.shows(ph.path, want)
    if v is True:
        return True
    if v is None and not V.ai_on():      # no AI this run: trust only labels/titles that name the slide's subject
        if ph.source in ("drive", "local"):
            return True
        stop = {"jamaica", "jamaican", "with", "your", "from", "this", "that", "they", "rental", "book", "drive", "there", "where", "what", "when", "best", "time", "minutes"}
        want = {w[:5] for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in stop}
        have = {w[:5] for w in re.findall(r"[a-z]{4,}", (ph.text or "").lower())}
        if "jamai" in have and want & have:
            return True
    post.setdefault("flags", []).append(f"Left out a photo that {'did not match' if v is False else 'could not be checked'}: {text[:60]}")
    return False

GETTING = re.compile(r"getting there|pick ?up (your car )?at|choose a road|drive yourself|from (mbj|kin|ocj)\b", re.I)

CITIES = ["kingston", "montego bay", "ocho rios", "negril", "port antonio", "mandeville", "treasure beach", "falmouth", "black river", "spanish town",
          "runaway bay", "savanna-la-mar", "port royal", "portland", "st ann", "st elizabeth", "lucea", "morant bay", "may pen", "discovery bay", "oracabessa"]

def place_queries(text):
    """Searches for the place a slide names: the place itself, then its town or parish (still the right part of Jamaica)."""
    t = (text or "").lower(); out = []
    try:
        A = load_yaml("attractions.yaml")["attractions"]
    except Exception:
        A = []
    hit = max((a for a in A if a["name"].lower().split(",")[0] in t), key=lambda a: len(a["name"]), default=None)
    if hit:
        n = hit["name"].split(",")[0]
        out += [f"{n} Jamaica", n, f"{hit['parish']} Jamaica"]
    k, st = find_place(t) if t else (None, None)
    if k and k in t:
        out += [f"{nice(k)} Jamaica", nice(k)] + ([f"{st['region']} Jamaica"] if st and st.get("region") else [])
    for c in sorted(CITIES, key=len, reverse=True):
        if re.search(r"\b" + re.escape(c) + r"\b", t):
            out += [f"{c} Jamaica", f"{c} Jamaica people", f"{c} Jamaica street"]
            break
    seen = set(); res = []
    for q in out:
        if q.lower() not in seen:
            seen.add(q.lower()); res.append(q)
    return res

def _matched(b, post, text, max_tries=8):
    """A photo that shows what the slide says: the place it names (then its town or parish), the people, the food or the activity.
    Our own labelled Drive photos first, then every web source. Each candidate is checked by Claude against the words."""
    from . import themes as TH
    tries = 0
    subj = post.get("subject_place")                       # the place the whole post is about
    if subj and GETTING.search(text or ""):
        ph = b.pk.theme_photo("road")                     # "getting there": a drive on a Jamaican road, not a photo of the airport town
        if ph and _fits(post, ph, "a scenic drive on a road in Jamaica"):
            post.setdefault("photos_extra", []).append({"id": ph.id, "name": ph.name})
            post.setdefault("flags", []).append(f"Slide photo (the drive): {ph.credit or 'our own photo'}")
            return ph
    if subj and not re.match(r"what to order", text or "", re.I):
        pq, tq = place_queries(subj), []                   # every other slide shows the place itself or its town / parish,
        if not pq:                                         # never a town or a dish the generic words happen to mention
            pq = [f"{subj} Jamaica"]
    else:
        pq, tq = place_queries(text), TH.slide_queries(text)
    if TH.FOOD.search(text or "") and not subj:
        qs = tq + pq[:2]                 # a dish: show the dish (a photo of the town is not a photo of its shrimp)
    else:
        qs = pq + tq
    for q in qs[:7]:
        w = [x for x in q.lower().replace("'", "").split() if len(x) > 3 and x not in ("jamaica", "jamaican", "people", "street")][:2]
        for _k in range(3):
            if tries >= max_tries:
                return None
            tries += 1
            ph = b.pk._own("scenery", None, None, about=w) if (w and _k == 0) else None
            ph = ph or b.pk.scene(q, None, words=w or None)
            ph = ph or b.pk.topic(q, w)                        # people, food, activities: widen the search beyond photos tagged 'Jamaica'
            if not ph:
                break                                          # this search has nothing left: try the next one
            if _fits(post, ph, f"{subj}: {text}" if subj else text):
                post.setdefault("photos_extra", []).append({"id": ph.id, "name": ph.name})
                post.setdefault("flags", []).append(f"Slide photo matched to '{q}': {ph.credit or 'our own photo'}")
                return ph
    return None

def _backdrop(b, post, text, typ):
    """Last resort before a text slide: a Jamaica photo for the post's topic that Claude says does not contradict the slide."""
    from . import themes as TH
    if TH.slide_queries(text) or find_place(text)[0]:
        return None                      # the slide names a dish, a place or people: only a photo of exactly that will do
    order = list(TYPE_THEMES.get(typ, TH.GENERIC_BOOKING)) + list(TH.GENERIC_BOOKING)
    for th in list(dict.fromkeys(order))[:5]:
        ph = b.pk.theme_photo(th)
        if ph and _fits(post, ph, f"{text} (a general photo of Jamaica is fine as long as it does not show a different named place, different people or different food)"):
            post.setdefault("flags", []).append(f"Slide photo ({th}), checked against the words: {ph.credit or 'our own photo'}")
            return ph
    return None

def _themed(b, post, typ, n):
    """n different Jamaica photos for slides of a story (road trips, food, river days, couples, families, groups...). Missing ones are simply left as text slides."""
    from . import themes as TH
    order = list(TYPE_THEMES.get(typ, TH.GENERIC_BOOKING)); b.rng.shuffle(order)
    out = []
    for th in order + [t for t in TH.GENERIC_BOOKING if t not in order]:
        if len(out) >= n:
            break
        ph = b.pk.theme_photo(th)
        if ph:
            b.led.record(ph.keys(), ph.hash, b.today, ph.source, ph.series)
            post.setdefault("photos_extra", []).append({"id": ph.id, "name": ph.name})
            post.setdefault("flags", []).append("Slide photo (%s): %s" % (th, ph.credit or "our own photo"))
            out.append(ph)
    return out

CAR_NAMES = re.compile(r"toyota|suzuki|honda|nissan|kia|hyundai|mazda|mitsubishi|subaru|\bmg\b|haval|gwm|jetour|foton|bmw|mercedes|audi|ford|chevrolet|suburban|\bbyd\b|volkswagen|isuzu|lexus|range rover|land rover|jeep", re.I)

def _slides(b, post, cover, items, closer, own_photos=None, typ=None):
    """items: [(heading, body)] ; closer: (heading, body). Returns the finished pages, 5 slides at most 6."""
    total = len(items) + 2
    post.setdefault("beat_lines", [h for h, _b in items])
    out = [(cover, 1350)]
    own_photos = dict(own_photos or {})
    typ = typ or post.get("type")
    if b.cfg["photos"].get("themed_slides", True):              # a photo behind every slide, not just words; a text card only when no fresh photo exists
        if post.get("_car_cat"):                                               # a post about a body style: our photos of such vehicles come before any scenery
            for i in range(len(items)):
                ph = b.car_shot(post) if i not in own_photos else None
                if ph:
                    own_photos[i] = ph; post.setdefault("photos_extra", []).append({"id": ph.id, "name": ph.name})
        free = [i for i, (h, _b) in enumerate(items) if i not in own_photos]
        for i in list(free):                                                   # first: a photo of what the slide actually talks about
            ph = _matched(b, post, " ".join(items[i]))
            if ph:
                own_photos[i] = ph; free.remove(i)
        # the rest: a general mood photo, but only behind slides that do not name a place, people or a dish
        # (a slide about Kingston with no Kingston photo stays a clean text slide rather than showing somewhere else)
        want = [i for i in free if not TH.slide_queries(" ".join(items[i])) and not find_place(" ".join(items[i]))[0]] + [None]
        got = _themed(b, post, typ, len(want))
        closer_ph = got.pop() if len(got) == len(want) else None
        for i, ph in zip([w for w in want if w is not None], got):
            own_photos[i] = ph
        for i, (h, body) in enumerate(items):                                  # never a bare text slide while a fitting photo can be found
            if i not in own_photos:
                ph = _backdrop(b, post, f"{h} {body}", typ)
                if ph: own_photos[i] = ph
        if typ in ("road", "car_hero") and hasattr(b, "car_shot"):             # car posts: our own car photos behind slides that name no model and no place
            for i, (h, body) in enumerate(items):
                if i not in own_photos and not CAR_NAMES.search(f"{h} {body}") and find_place(f"{h} {body}")[0] in (None, "jamaica"):
                    ph = b.car_shot(post)
                    if not ph: break
                    own_photos[i] = ph; post.setdefault("photos_extra", []).append({"id": ph.id, "name": ph.name})
        for i, (h, body) in enumerate(items):                                  # still short of photos: our own unused ones (2 a post, so the library lasts)
            if len(own_photos) >= 2: break
            if i not in own_photos and hasattr(b, "launch_photo") and not h.startswith("Where it is") and find_place(f"{h} {body}")[0] in (None, "jamaica"):      # a named place never gets another place's photo
                ph = b.launch_photo(post, f"{h} {body}")
                if ph:
                    own_photos[i] = ph
                    post.setdefault("photos_extra", []).append({"id": ph.id, "name": ph.name})
        if closer_ph is None:
            closer_ph = _backdrop(b, post, " ".join(closer[:2]), typ)
        if closer_ph is not None:
            closer = tuple(closer) + (closer_ph,)
    keep = [i for i in range(len(items)) if i in own_photos]
    if keep and len(keep) < len(items):    # slides with no matching photo are left out (never the wrong photo, never a bare text slide)
        post.setdefault("flags", []).append(f"Left out {len(items) - len(keep)} slide(s) with no matching photo")
        items = [items[i] for i in keep]; own_photos = {n: own_photos[i] for n, i in enumerate(keep)}
        post["beat_lines"] = [h for h, _b in items]
        total = len(items) + 2
    for i, (h, body) in enumerate(items):
        ph = own_photos.get(i)
        if ph:
            out.append((T.photoslide(ph.path, i + 2, total, h, body), 1350))
        else:
            out.append((T.slide(i + 2, total, h, body, alt=bool(i % 2)), 1350))
    if len(closer) > 2:
        out.append((T.photoslide(closer[2].path, total, total, closer[0], closer[1], cta=True), 1350))
    else:
        out.append((T.slide(total, total, closer[0], closer[1], alt=bool(len(items) % 2), cta=True), 1350))
    return out

def place_story(b, post, pages, kind, e, confirmed, credit):
    key, st = find_place(e["place"]) if confirmed else (None, None)
    pl = e["place"] if confirmed else None
    if pl:
        post["subject_place"] = pl + (f", {st['region']}" if st and st.get("region") else "")
    if not st:
        st = {"do": "Hills, villages and views you cannot see from a resort. Your own car means your own timetable.",
              "drive": "Pick up at Kingston, Norman Manley, Montego Bay offices, MBJ or OCJ and choose a road.",
              "near": "Leave room for roadside stops. Waterfalls, beaches, jerk and coffee are all a drive away."}
        closers = CLOSE_THEME
        theme = True
    else:
        theme = bool(st.get("theme"))
        closers = CLOSE_THEME if theme else CLOSE_PLACE
    c = b.rng.choice(closers)
    closer = (c[0].format(p=(e["place"] if pl else "Jamaica")), c[1])
    items = [("What you will love.", st["do"]), ("Getting there.", st["drive"]), ("Make a day of it.", st["near"]), price_slide(b)]
    photos = {}
    if key and not theme:                                   # a real photo behind each stop slide, a different shot each time
        for i in range(3):
            x = b.story_photo(post, key)
            if x:
                photos[i] = x
    cover = pages[0][0]
    ph = b.last.get("ph")
    if ph is not None and pl and not theme:                 # slide 1 promises a saveable plan, with numbers
        nm = e["place"]
        cover = (T.hero(ph.path, "DISCOVER " + nm.upper(), nm + " in 1 day.", "3 stops. 1 rental car.", "Swipe for the drive, the stops and the price.", at="b") if ph.portrait
                 else T.split(ph.path, "DISCOVER " + nm.upper(), nm + " in 1 day. 3 stops. 1 rental car.", "Swipe for the drive, the stops and the price.", palette="green"))
    out = _slides(b, post, cover, items, closer, photos, typ=kind)
    seo = f"{pl} Jamaica by rental car: how to get there, what to do nearby and how to book." if pl else "Jamaica road trip idea by rental car: where to go, how to get there and how to book."
    text = seo + "\n\n" + post["copy_text"] + f"\n\n{st['do']}\n\nGetting there: {st['drive']}\n\n{st['near']}"
    post["copy_text"] = text
    post["caption"] = b.cap(post, kind, text, None, credit=credit, place=pl)
    return out

def car_story(b, post, pages, big):
    _T = "car_hero"
    ROUTES = ["blue mountains", "port antonio", "negril", "ocho rios", "treasure beach", "dunn's river falls", "ys falls", "reach falls",
              "mayfield falls", "seven mile beach", "martha brae", "port royal", "boston bay", "black river"]
    P = [(k, stories()["places"][k]) for k in ROUTES if k in stories()["places"]]
    k, v = P[b.rng.randrange(len(P))]
    if big:
        items = [("Room for everyone.", "7, 12 and 15 seaters. Family trips, church groups and teams stay together."),
                 ("Plan the route.", f"{nice(k)}: {v['do']}"),
                 ("Book early.", "Big vehicles are limited and December is busy. Reserve yours today.")]
    else:
        items = [("Choose your ride.", "Browse real cars with real photos on arahrides.com and pick the one you want to drive."),
                 ("Pick your route.", f"{nice(k)}: {v['do']}"),
                 ("Pick it up.", f"{PICKUPS} Collect your car and go.")]
    items.append(price_slide(b))
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ=_T)

def qa_story(b, post, pages, e):
    _T = "qa"
    so = stories()["qa_so"].get(e["q"]) or "Ready when you are. Choose your car at arahrides.com."
    items = [("The answer.", e["a"]), ("What that means.", so), ("Book in 3 steps.", BOOK3)]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ=_T)

def tip_story(b, post, pages, e):
    _T = "tip"
    S = stories()["tip_so"]
    so = S.get(e["h"]) or (S["default_patois"] if e.get("k") == "PATOIS 101" else "Put it to use on your next drive.")
    items = [("The detail.", e["b"]), ("On your trip.", so), ("Book in 3 steps.", BOOK3)]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ=_T)

def brand_story(b, post, pages, e):
    _T = "brand"
    items = [("Choose your car.", "Browse real cars with real photos on arahrides.com and pick the one you want to drive."),
             ("Pick up where you land.", PICKUPS),
             ("Ask Winston.", "Quote, booking and questions on WhatsApp, 24/7. Pay by Stripe.")]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ=_T)

def chat_story(b, post, pages, e):
    _T = "chat"
    items = [("Step 1: Say Hi.", "Message Winston on WhatsApp. No app to download."),
             ("Step 2: Get a quote.", "Tell Winston your dates and pickup spot."),
             ("Step 3: Book and pay.", "Pay by Stripe to confirm. Then go see Jamaica.")]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ=_T)

def trust_story(b, post, pages, e):
    _T = "trust"
    items = [("The team.", e["b"]), ("Real cars.", "Browse real cars with real photos on arahrides.com."),
             ("Say Hi to Winston.", "Questions? Winston answers on WhatsApp, 24/7.")]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ=_T)

def _event_files(m, pattern):
    from pathlib import Path as _P
    import re as _re
    root = _P(__file__).resolve().parent.parent / "content"
    k = (m.get("k", "") + " " + m.get("h", "")).lower()
    out = []
    for f in sorted(root.glob(pattern)):
        stem = _re.sub(r"_\d+$", "", f.stem.split("_", 1)[1] if pattern.startswith("poster") else f.stem)
        stem = stem.replace("poster_", "").replace("event_", "")
        if stem.replace("_", " ") in k:
            out.append(f)
    return out

def _event_poster(m):
    """content/poster_<event words>[_N].jpg are the event's finished posters (for example poster_jamaica_cup.jpg, poster_mouttet_mile_1.jpg)."""
    return _event_files(m, "poster_*.jpg")

def _event_reel(post, m):
    """content/reels/event_<event words>.mp4 is that event's own video. It goes out as the Reel in the final week before the event and during it."""
    import datetime as _dt
    vids = _event_files(m, "reels/event_*.mp4")
    try:
        left = (_dt.date.fromisoformat(str(m["date"])) - _dt.date.fromisoformat(post["date"])).days
    except Exception:
        return
    if left <= 7:
        post["event_reel_flag"] = True               # no video supplied: still goes out as an animated slideshow Reel
    if left <= 7 and vids:
        post["event_reel_src"] = str(vids[0])

def moment_story(b, post, pages, m):
    _T = "moment"
    posters = _event_poster(m) if m.get("event") else []
    if m.get("event") and len(posters) >= 2:                  # several finished posters: they are the first slides, then how to get there, the price, book
        key, stp = find_place(m.get("place", ""))
        n = len(posters[:3]); total = n + 3
        drive = (stp or {}).get("drive") or PICKUPS
        out = [(T.posterfull(f), 1350) for f in posters[:3]]
        out.append((T.slide(n + 1, total, "Drive there.", drive + " " + m.get("note", ""), alt=False), 1350))
        ph, pb = price_slide(b)
        out.append((T.slide(n + 2, total, ph, pb, alt=True), 1350))
        cl = b.rng.choice(CLOSE_GENERAL)
        out.append((T.slide(total, total, cl[0], cl[1], alt=False, cta=True), 1350))
        post.setdefault("flags", []).append("Slides 1 to %d are the supplied event posters, unchanged" % n)
        _event_reel(post, m)
        return out
    if m.get("event") and len(posters) == 1:
        pages = [(T.posterslide(posters[0], m.get("k", ""), m.get("h", ""), "Pick up at MBJ and drive there your way."), 1350)] + list(pages[1:])
        post.setdefault("flags", []).append("Cover is the supplied event poster")
        _event_reel(post, m)
    if m.get("event"):                                       # an upcoming event: what, when/where, how to drive there, the price, book
        key, stp = find_place(m.get("place", ""))
        items = [("What is on.", m["b"]), ("When and where.", f"{m['badge'].title().replace('–', ' to ')}. {m['where']}."),
                 ("Drive there.", (stp or {}).get("drive") or PICKUPS), price_slide(b)]
        photos = {}
        et = TH.event_theme(m.get("k", ""), m.get("h", ""))
        if et:                                               # a sport or activity: its own photos (e.g. tennis courts), then the place
            for i in (0, 1):
                x = b.pk.theme_photo(et)
                if x:
                    photos[i] = x; post.setdefault("flags", []).append(x.flags[0])
        if key:
            for i in (0, 1):
                if i in photos: continue
                x = b.story_photo(post, key)
                if x: photos[i] = x
        _event_reel(post, m)
        cover = pages[0][0]
        if et:
            c = b.pk.theme_photo(et)
            if c:
                cover = T.ccover(c.path, m.get("k", ""), m.get("h", ""), "Swipe for the details."); post.setdefault("flags", []).append(c.flags[0])
        return _slides(b, post, cover, items, b.rng.choice(CLOSE_GENERAL), photos, typ="moment")
    if m.get("theme"):                                       # a seasonal campaign (Christmas...): its own photos on the cover and slides
        ph = []
        if post.get("promo"):                                # the cyber promo: our newest cars first (outside on the cover, inside on a slide), never named
            try:
                c = b.pk._own("car", tag="cyber-promo", exterior=True)
                if c:
                    ph.append(c)
                    i = b.pk._own("car", tag="cyber-promo")
                    if i: ph.append(i)
                    post.setdefault("flags", []).append("Shows new fleet cars that are not on the site yet (no model named in the post)")
            except Exception:
                ph = []
        ph += [b.pk.theme_photo(m["theme"]) for _ in range(3 - len(ph))]
        for x in ph:
            if x: post.setdefault("flags", []).append(x.flags[0])
        cover = T.ccover(ph[0].path, m.get("k", ""), m.get("h", ""), "Swipe for the plan.") if ph[0] else pages[0][0]
        its = [(m.get("s1", "Plan your wheels."), m["b"]), ("Pick up where you land.", PICKUPS), price_slide(b)]
        return _slides(b, post, cover, its, b.rng.choice(CLOSE_GENERAL), {0: ph[1], 1: ph[2]} if ph[1] and ph[2] else {}, typ=_T)
    items = [("Plan your wheels.", "Cars are limited around busy dates. Reserve yours at arahrides.com."),
             ("Pick up where you land.", PICKUPS), ("Book in 3 steps.", BOOK3)]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ=_T)

SPOT_WHY = {"beach": "Clear water, soft sand and a slower pace. Bring a towel and stay for the afternoon.",
            "waterfall": "Cool water, green all around and a swim at the end of the walk. Wear shoes that can get wet.",
            "river": "Calm water and shade. A good half day away from the crowds.",
            "cave": "Limestone caves are part of Jamaica's hidden side. Go with a local guide where one is offered.",
            "mountain": "Cool air, big views and quiet roads. Go early for the clearest sky.",
            "heritage": "Real places where Jamaica's story happened. Take your time and take the photos.",
            "garden": "Plants, birds and shade. An easy stop for families.",
            "food": "Local flavour, the way Jamaicans eat it. Come hungry.",
            "lighthouse": "Sea views at the edge of the island. Best near sunset.",
            "adventure": "A full day out. Book ahead where you can."}

FOR_WHO = {"Hatchback": "Easy to park and easy on gas. Great for one or two people.", "Sedan": "Room for four and the luggage. Smooth on the highway.",
           "SUV": "A higher seat and more room for the family and the bags.", "7 Seater": "Seats seven. One car for the whole family.",
           "Luxury Vehicles": "Arrive in style. Weddings, business trips and special nights.", "Mini Bus": "Up to 15 people. The whole crew in one vehicle."}

def deal_story(b, post, pages, e):
    """Car photo cover -> price -> deposit -> who it's for -> book. Inner slides use more photos of the same model when we have them."""
    post["_car_kind"] = {"SUV": "SUV or crossover", "Sedan": "sedan", "Hatchback": "hatchback", "7 Seater": "seven-seat minivan or three-row SUV", "Mini Bus": "minibus or passenger van",
                         "Luxury Vehicles": "luxury car"}.get(e["category"], e["category"]) if e.get("style") else e["model"]      # slides only show this kind of car
    if e.get("style"): post["_car_cat"] = e["category"]
    if e.get("style"):                                  # body-style post: no slide puts a model name on a photo of another car
        items = [("The price.", f"{e['style']} from US${e['price']} a day: " + ", ".join(e["names"]) + " and more. Base rates; holiday dates can cost more."),
                 ("The deposit.", f"Deposits from US${min(e['low_deposit'], e['deposit_at_price'])} on some units, released after you return the car under the rental terms."),
                 ("Who it's for.", FOR_WHO.get(e["category"], "Choose the car you want to drive."))]
        post["beat_lines"] = [f"From US${e['price']} a day", ", ".join(e["names"][:2]), FOR_WHO.get(e["category"], "").split(".")[0] + ".", "Check availability: arahrides.com or Winston"]
        return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), {}, typ="road")
    extra = []
    ph, _st = b.camp_car_photo(e["model"], e["category"], exterior=False)      # one more fleet photo (outside or inside) of this car; the other slides show Jamaica
    if ph and not _st: extra.append(ph)
    dep = f"US${e['deposit_at_price']} on this rate." + (f" Some {e['model']} units have a deposit of just US${e['low_deposit']}." if e["low_deposit"] < e["deposit_at_price"] else "")
    items = [("The price.", f"From US${e['price']} a day. That's the base rate; holiday dates can cost more. Check availability and your price at www.arahrides.com or with Winston on WhatsApp."),
             ("The deposit.", dep + " It's released after you return the car, under the rental terms."),
             ("Who it's for.", FOR_WHO.get(e["category"], "Choose the car you want to drive."))]
    for _ in range(2 if extra else 3):                  # and more of the same car, so that every slide and Reel scene has its own picture
        x = b.pk._own("car", None, None, about=b._car_words(e["model"]), about_not=b.CAR_NOT.get(e["model"].lower()), same_post=True)
        if not x: break
        extra.append(x)
    own = {i: x for i, x in enumerate(extra[:3])}
    post["beat_lines"] = [f"From US${e['price']} a day", f"Deposit just US${min(e['deposit_at_price'], e['low_deposit'])}" if min(e['deposit_at_price'], e['low_deposit']) <= 300 else f"Deposit US${e['deposit_at_price']}",
                          FOR_WHO.get(e["category"], "Choose your car.").split(".")[0] + ".", "Book in minutes: website or WhatsApp Winston"]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), own, typ="road")

def deposits_story(b, post, pages, e):
    """One slide per low-deposit car, with its photo where we have one."""
    items, own = [], {}
    cover_done = False
    for i, (c, ph, _st) in enumerate(e["cars"]):
        items.append((f"{c['model']}: US${c['low_deposit']} deposit.", f"From US${c['price_at_low_deposit']} a day. {c['category']}."))
        if ph and not cover_done:                  # the first car's photo is the cover; its slide gets a second photo, never the same one
            cover_done = True; ph, similar = b.camp_car_photo(c["model"], c["category"], exterior=False)
            if similar: ph = None              # the slide names the model: another car is never shown there
        if ph: own[i] = ph
    cars = [x for x in e["cars"] if x[1]]
    post["hook_line"] = f"Low deposit: {cars[0][0]['model']}, just US${cars[0][0]['low_deposit']}" if cars else None
    post["beat_lines"] = [f"{c['model']}: US${c['low_deposit']} deposit" for c, _p, _s in cars[1:]] + ["Book in minutes: arahrides.com"]
    items.append(("How deposits work.", "Paid when you pick up the car and released after you return it, under the rental terms. Ask Winston on WhatsApp for any car's deposit."))
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), own, typ="road")

def spotlight_story(b, post, pages, e):
    """Cover (a real photo of the place) + where + why go + getting there + price + book."""
    post["subject_place"] = f"{e['name']}, {e['parish']}"
    where = f"{e['name']}, {e['parish']}." + (f" {e['about']}." if e.get("about") else "")
    items = [("Where it is.", where)] + ([("What to order.", e["eat"] + ".")] if e.get("eat") else []) + [("Why go.", SPOT_WHY.get(e["cat"], "A side of Jamaica most visitors never see.")),
             ("Getting there.", f"Pick up your car at {e['airport']} and drive yourself. Hours and fees can change, so check before you go."), price_slide(b)]
    post["beat_lines"] = [f"📍 {e['name']}, {e['parish']}", (f"Order: {e['eat'].split(',')[0]}" if e.get("eat") else SPOT_WHY.get(e["cat"], "See the real Jamaica.").split(".")[0] + "."),
                          f"Pick up your car at {e['airport']}.", "Book in minutes at arahrides.com"]
    return _slides(b, post, pages[0][0], items, b.rng.choice(CLOSE_GENERAL), typ="place")

def journey_story(b, post, pages, j):
    """Cover + 3 story beats + price + book. Every slide gets its own real Jamaica photo; none is reused (the picker records each one)."""
    pl = list(j.get("places", [])) + [None] * 4
    def photo(i, text=""):
        x = _matched(b, post, text) if text else None
        for _t in range(3):                                   # place photo, then topic photo; each must fit the words
            if x: break
            y = (b.story_photo(post, pl[i]) if pl[i] and _t == 0 else None) or b.pk.theme_photo(j.get("theme", "road"))
            if y and (not text or _fits(post, y, f"{text} ({pl[i] or ''})")):
                x = y
        if x and not text: post.setdefault("flags", []).append(f"Story photo ({pl[i] or j.get('theme')}): {x.credit or 'our own photo'}")
        return x
    c = photo(0, j["h"] + " " + j["k"])
    cover = T.ccover(c.path, j["k"], j["h"], "Swipe for the story.") if c else pages[0][0]
    items, own = [], {}
    for i, (h, t) in enumerate(j["beats"]):
        items.append((h, t)); x = photo(i + 1, h + " " + t)
        if x: own[i] = x
    items.append(price_slide(b))
    return _slides(b, post, cover, items, b.rng.choice(CLOSE_GENERAL), own)

def versus_story(b, post, pages, e):
    ph = b.cover_photo(post, "", "road")
    cover = T.ccover(ph.path, e["k"], e["h"], "Swipe to compare.") if ph else T.ccover_plain(e["k"], e["h"], "Swipe to compare.")
    items = [("Other companies.", ". ".join(e["them"]) + "."), ("Arah Rides.", ". ".join(e["us"]) + "."),
             ("Choose your car.", "Browse real cars with real photos on arahrides.com.")]
    return _slides(b, post, cover, items, b.rng.choice(CLOSE_GENERAL), typ="versus")

def list_story(b, post, pages, e):
    items = [(x, "") for x in e["items"]][:4]
    ph = b.cover_photo(post, " ".join(e["items"][:2]), "road")
    cover = T.ccover(ph.path, e["k"], e["h"], "Swipe through.") if ph else T.ccover_plain(e["k"], e["h"], "Swipe through.")
    if len(e["items"]) >= 5:                                 # six slides is the limit: the last item carries the button
        out = [(cover, 1350)]
        its = e["items"][:5]
        for i, x in enumerate(its):
            out.append((T.slide(i + 2, 6, x, "", alt=bool(i % 2), cta=(i == len(its) - 1)), 1350))
        return out
    return _slides(b, post, cover, items, b.rng.choice(CLOSE_GENERAL))

def build(b, post, typ, pages):
    kind, e = b.last["kind"], b.last["e"]
    if typ in ("place", "experience"):
        return place_story(b, post, pages, typ, e, b.last["ok"], b.last["credit"])
    if typ == "car_hero":
        return car_story(b, post, pages, b.last.get("big", False))
    if typ == "qa":
        return qa_story(b, post, pages, e)
    if typ == "tip":
        return tip_story(b, post, pages, e)
    if typ == "chat":
        return chat_story(b, post, pages, e)
    if typ == "trust":
        return trust_story(b, post, pages, e)
    if typ == "moment":
        return moment_story(b, post, pages, e)
    if typ == "deal":
        return deal_story(b, post, pages, e)
    if typ == "deposits":
        return deposits_story(b, post, pages, e)
    if typ == "spotlight":
        return spotlight_story(b, post, pages, e)
    if typ in ("journey", "trend"):
        return journey_story(b, post, pages, e)
    if typ == "versus":
        return versus_story(b, post, pages, e)
    if typ == "list":
        return list_story(b, post, pages, e)
    return brand_story(b, post, pages, e)          # brand and anything else
