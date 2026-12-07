"""The house style every Reel follows (the "style sheet" from the video): fonts, caption look, colours, pacing, transitions.

content/reel_style.yaml is the style in use. You can edit it by hand.
Or let Gemini write it from Reels you love: put up to 5 of them in the Drive folder "References" (inside the Arah Drive folder the
autopilot already reads) and/or paste YouTube links in content/reel_references.txt, then run the "Reel style" workflow.
Gemini watches them and writes a proposed style to docs/style/proposed.yaml. It shows on the review page with an Approve button;
from the next draft on, every Reel follows the approved style.
"""
import base64, copy, json, logging, re, subprocess, tempfile
from pathlib import Path

from .config import ROOT

log = logging.getLogger("autopilot")
DOCS = ROOT / "docs"
FILE = ROOT / "content" / "reel_style.yaml"
PROPOSED = DOCS / "style" / "proposed.yaml"
DECISION = DOCS / "decisions" / "reel-style.json"
REF_LINKS = ROOT / "content" / "reel_references.txt"

DEFAULT = {
    "fonts": {"main": "Poppins", "accent": "Playfair Display"},
    "caption": {
        "look": "gold_word",        # gold_word: one key word in gold italic serif (the style in the reference video). box: the last words in a gold box
        "color": "#FFFFFF",
        "accent": "#E8A93A",
        "dark": "#1A1F1C",
        "size_hook": 104,
        "size": 84,
        "word_step": 0.07,          # a new word every 0.07 s
        "words_per_caption": 3,     # talking clips: how many words show at once
    },
    "pacing": {"hook_beats": 3, "shot_beats": 2, "clip_beats": 4, "end_beats": 4, "bpm": 120, "cut_pauses_over": 0.35},
    "transitions": ["fadeblack", "slideleft", "smoothup", "slideright", "fade", "smoothleft"],
    "music": {"under_voice": 0.10, "alone": 0.9},
}

_CACHE = None

def _merge(a, b):
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif v not in (None, "", []):
            out[k] = v
    return out

def _yaml(p):
    try:
        import yaml
        return yaml.safe_load(Path(p).read_text()) or {}
    except Exception:
        return {}

def approved_proposal():
    """The proposed style, if you approved this exact version on the review page."""
    if not PROPOSED.exists() or not DECISION.exists():
        return None
    try:
        d = json.loads(DECISION.read_text())
        prop = _yaml(PROPOSED)
        if d.get("decision") == "approve" and str(d.get("version")) == str(prop.get("version")):
            return prop
    except Exception:
        pass
    return None

def load(fresh=False):
    global _CACHE
    if _CACHE is not None and not fresh:
        return _CACHE
    st = _merge(DEFAULT, _yaml(FILE))
    prop = approved_proposal()
    if prop:
        st = _merge(st, {k: v for k, v in prop.items() if k in DEFAULT})
    _check(st)
    _CACHE = st
    return st

def _check(st):
    """Keeps a hand edit or a Gemini proposal from breaking the Reels."""
    c = st["caption"]
    for k in ("color", "accent", "dark"):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c.get(k, ""))):
            c[k] = DEFAULT["caption"][k]
    if c.get("look") not in ("gold_word", "box"):
        c["look"] = "gold_word"
    c["size_hook"] = max(70, min(130, int(c.get("size_hook") or 104)))
    c["size"] = max(60, min(110, int(c.get("size") or 84)))
    c["word_step"] = max(0.03, min(0.2, float(c.get("word_step") or 0.07)))
    c["words_per_caption"] = max(1, min(5, int(c.get("words_per_caption") or 3)))
    p = st["pacing"]
    for k, lo, hi in (("hook_beats", 2, 6), ("shot_beats", 1, 6), ("clip_beats", 2, 8), ("end_beats", 2, 8)):
        p[k] = max(lo, min(hi, int(p.get(k) or DEFAULT["pacing"][k])))
    p["bpm"] = max(80, min(150, int(p.get("bpm") or 120)))
    p["cut_pauses_over"] = max(0.15, min(1.0, float(p.get("cut_pauses_over") or 0.35)))
    ok = {"fade", "fadeblack", "slideleft", "slideright", "slideup", "slidedown", "smoothleft", "smoothright", "smoothup", "smoothdown",
          "wipeleft", "wiperight", "zoomin", "dissolve", "hblur", "squeezeh", "squeezev"}
    st["transitions"] = [t for t in st.get("transitions") or [] if t in ok] or list(DEFAULT["transitions"])
    for k in ("main", "accent"):
        st["fonts"][k] = re.sub(r"[^A-Za-z0-9 \-]", "", str(st["fonts"].get(k) or DEFAULT["fonts"][k]))[:40]
    m = st.get("music") or {}
    st["music"] = {"under_voice": max(0.02, min(0.4, float(m.get("under_voice", 0.1)))), "alone": max(0.2, min(1.0, float(m.get("alone", 0.9))))}

STOP = set(("a an the and or but to of in on at for with from by is are was be it its this that you your we our us my me i so do does not no "
             "right there here every just really very then back when what where will can get got all one out up down over off into "
             "they them their have has had would could should about more most some any each other than too also only even").split())
PRIORITY = re.compile(r"^(\d[\d,.$%]*|free|never|no|nobody|every|secret|best|worst|cheap|cheapest|airport|deposit|winston|jamaica|negril|kingston|"
                      r"montego|ocho|portland|mandeville|beach|falls|waterfall|island|drive|car|cars|today|now|why|how|stop|before|coconut|coast|crew|road|vendors?)$", re.I)

def key_word(words):
    """The one word that carries the line (shown in gold italic): a number, a place, a strong word, else the longest word."""
    best, score = None, -1
    for i, w in enumerate(words):
        bare = re.sub(r"[^\w$%]", "", w)
        if not bare or bare.lower() in STOP:
            continue
        s = len(bare) + (12 if PRIORITY.match(bare) else 0) + (1 if i >= len(words) // 2 else 0)
        if s > score:
            best, score = i, s
    return best if best is not None else len(words) - 1


# ---- Gemini watches the Reels you love and writes the style sheet

PROMPT = """You are a senior short-form video editor. These are Reels the owner of Arah Rides (a car rental marketplace in Jamaica) loves.
Break them down into ONE house style our Reels should follow. Look closely at: fonts (name the closest free Google Font), caption look
(one key word highlighted in a second colour/italic font, or a box behind the last words), caption size, colours, how fast words appear,
how long each shot lasts, the transitions between shots, and how loud the music sits under a voice.
Reply with JSON only:
{"summary": "<2 sentences in plain words: what makes these Reels work>",
 "fonts": {"main": "<Google Font>", "accent": "<Google Font for the highlighted word>"},
 "caption": {"look": "gold_word|box", "color": "#RRGGBB", "accent": "#RRGGBB", "size_hook": <70-130 px at 1080 wide>, "size": <60-110>,
             "word_step": <seconds between words, 0.03-0.2>, "words_per_caption": <1-5>},
 "pacing": {"hook_beats": <2-6>, "shot_beats": <1-6>, "clip_beats": <2-8>, "end_beats": <2-8>, "bpm": <80-150>, "cut_pauses_over": <0.15-1.0 seconds>},
 "transitions": ["<ffmpeg xfade names: fade, fadeblack, slideleft, slideright, slideup, smoothleft, smoothup, zoomin, dissolve, hblur, wipeleft>"],
 "music": {"under_voice": <0.02-0.4>, "alone": <0.2-1.0>},
 "notes": ["<up to 5 short editing rules we should copy, e.g. 'first word on screen in the first 0.3 s'>"]}
Our brand colours are gold #E8A93A, dark green #1A1F1C and white: keep them unless the Reels clearly use something better."""

def _video_part(path, max_mb=18):
    """A reference video as an inline part for Gemini (shrunk to 480p and at most 60 s so it fits)."""
    path = Path(path)
    small = path.with_name(path.stem + "_480.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-t", "60", "-vf", "scale=-2:480", "-r", "24",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "64k", str(small)], timeout=300, check=True)
    data = small.read_bytes()
    if len(data) > max_mb << 20:
        return None
    return {"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(data).decode()}}

def references():
    """-> list of Gemini parts: the videos in the Drive "References" folder (at most 5) and YouTube links in content/reel_references.txt."""
    parts, names = [], []
    links = []
    if REF_LINKS.exists():
        links = [l.strip() for l in REF_LINKS.read_text().splitlines() if re.match(r"https?://(www\.)?(youtube\.com|youtu\.be)/", l.strip())]
    for u in links[:5]:
        parts.append({"file_data": {"file_uri": u}}); names.append(u)
    try:
        from . import webvideo as WV, footage as FT
        WV._own_list()
        tmp = Path(tempfile.mkdtemp(prefix="refs_"))
        for h in WV.REFS[:max(0, 5 - len(parts))]:
            dest = tmp / (h["drive"] + ".mp4")
            if FT.drive_download(h["drive"], dest):
                p = _video_part(dest)
                if p:
                    parts.append(p); names.append(h.get("name", h["drive"]))
    except Exception as e:
        log.warning("reference Reels from Drive skipped: %s", e)
    return parts, names

def propose(cfg):
    """Gemini watches the reference Reels and writes docs/style/proposed.yaml (you approve it on the review page)."""
    from . import vision as V
    import datetime as dt, yaml
    parts, names = references()
    if not parts:
        return "No reference Reels found: put up to 5 Reels you love in the Drive folder 'References', or YouTube links in content/reel_references.txt."
    if not V.ai_on():
        return "Gemini is off (no key), so the style could not be written."
    txt = V.ask(parts + [PROMPT], 1500) or ""
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        return "Gemini did not return a style this time: run the workflow again."
    st = json.loads(m.group(0))
    clean = _merge(DEFAULT, {k: st.get(k) for k in DEFAULT})
    _check(clean)
    clean["summary"] = str(st.get("summary", ""))[:400]
    clean["notes"] = [str(n)[:140] for n in (st.get("notes") or [])][:5]
    clean["references"] = names
    clean["version"] = dt.datetime.utcnow().strftime("%Y%m%d%H%M")
    PROPOSED.parent.mkdir(parents=True, exist_ok=True)
    PROPOSED.write_text("# Proposed Reel style, written by Gemini from your reference Reels. Approve it on the review page.\n"
                        + yaml.safe_dump(clean, sort_keys=False, allow_unicode=True))
    (DOCS / "style" / "proposed.json").write_text(json.dumps(clean, indent=1))
    return f"Proposed a Reel style from {len(names)} reference Reel(s): {clean['summary']}"
