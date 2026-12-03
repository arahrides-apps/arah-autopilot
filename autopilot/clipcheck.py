"""Open-source photo checks that need no key and have no daily limit: OpenAI's CLIP model (MIT licence), run on the
GitHub runner with onnxruntime. It compares a photo with short descriptions and says which fits best.

Used for two things:
  1. keep out photos that do not belong in an Arah Rides post: someone smoking, a car with a gift bow in a showroom,
     a close-up of a plant or an insect, a drawing or map, an old black-and-white photo, a page of text
  2. rank photos of a place by how well they show it (Negril: a white-sand beach and turquoise sea, not a jetty full of boats)

Model files: CLIP ViT-B/32 converted to ONNX, downloaded once from a public GitHub release (checked with SHA-256)
and kept in the run cache.
"""
import json, logging, hashlib, pathlib, re, urllib.request
log = logging.getLogger("clip")

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIR = ROOT / "cache" / "models" / "clip"
REL = "https://github.com/CoresCode/VectorVision/releases/download/models-v1/"
FILES = ("clip_vision_fp16.onnx", "clip_text_fp16.onnx", "tokenizer.json")
MEAN = (0.48145466, 0.4578275, 0.40821073)
STD = (0.26862954, 0.26130258, 0.27577711)
_M = {"tried": False, "vis": None, "txt": None, "tok": None}
_IMG, _TXT = {}, {}
STATS = {"checked": 0, "refused": 0, "why": {}}


# ------------------------------------------------------------------ model files
def _download():
    DIR.mkdir(parents=True, exist_ok=True)
    man = DIR / "manifest.json"
    if not man.exists():
        urllib.request.urlretrieve(REL + "manifest.json", man)
    files = json.loads(man.read_text())["files"]
    for name in FILES:
        out = DIR / name
        info = files[name]
        if out.exists() and out.stat().st_size == info["size"]:
            continue
        parts = info.get("parts") or [{"name": name, "size": info["size"], "sha256": info["sha256"]}]
        tmp = out.with_suffix(out.suffix + ".part")
        with open(tmp, "wb") as o:
            for p in parts:
                data = urllib.request.urlopen(REL + p["name"], timeout=120).read()
                if hashlib.sha256(data).hexdigest() != p["sha256"]:
                    raise ValueError("checksum mismatch: " + p["name"])
                o.write(data)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != info["sha256"]:
            tmp.unlink(missing_ok=True); raise ValueError("checksum mismatch: " + name)
        tmp.rename(out)


def ready():
    if _M["tried"]:
        return _M["vis"] is not None
    _M["tried"] = True
    try:
        import onnxruntime as ort
        _download()
        so = ort.SessionOptions(); so.log_severity_level = 3
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL   # this half-precision model runs 60x slower with ORT's graph rewrites
        _M["vis"] = ort.InferenceSession(str(DIR / FILES[0]), so, providers=["CPUExecutionProvider"])
        _M["txt"] = ort.InferenceSession(str(DIR / FILES[1]), so, providers=["CPUExecutionProvider"])
        _M["tok"] = _Tok(DIR / FILES[2])
    except Exception as e:
        log.warning("CLIP checks not available: %s", e)
        _M["vis"] = None
    return _M["vis"] is not None


# ------------------------------------------------------------------ tokenizer (CLIP byte-level BPE, from tokenizer.json)
def _bytes_to_unicode():
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]; n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b); cs.append(256 + n); n += 1
    return dict(zip(bs, map(chr, cs)))


class _Tok:
    PAT = re.compile(r"<\|startoftext\|>|<\|endoftext\|>|'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|[^\s\w]+|_+", re.I)

    def __init__(self, path):
        m = json.loads(pathlib.Path(path).read_text())["model"]
        self.vocab = m["vocab"]
        self.ranks = {tuple(x if isinstance(x, list) else x.split(" ")): i for i, x in enumerate(m["merges"])}
        self.b2u = _bytes_to_unicode()
        self.cache = {}

    def _bpe(self, token):
        if token in self.cache:
            return self.cache[token]
        word = list(token[:-1]) + [token[-1] + "</w>"]
        while len(word) > 1:
            pairs = {(word[i], word[i + 1]) for i in range(len(word) - 1)}
            best = min(pairs, key=lambda p: self.ranks.get(p, 1e12))
            if best not in self.ranks:
                break
            a, b = best; new = []; i = 0
            while i < len(word):
                if i < len(word) - 1 and word[i] == a and word[i + 1] == b:
                    new.append(a + b); i += 2
                else:
                    new.append(word[i]); i += 1
            word = new
        self.cache[token] = word
        return word

    def encode(self, text, length=77):
        text = re.sub(r"\s+", " ", text).strip().lower()
        ids = [49406]
        for t in self.PAT.findall(text):
            t = "".join(self.b2u[b] for b in t.encode("utf-8"))
            ids += [self.vocab[w] for w in self._bpe(t) if w in self.vocab]
        ids = ids[:length - 1] + [49407]
        mask = [1] * len(ids) + [0] * (length - len(ids))
        return ids + [49407] * (length - len(ids)), mask


# ------------------------------------------------------------------ embeddings
def _norm(v):
    import numpy as np
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-8)


def image_vec(path):
    import numpy as np
    from PIL import Image
    k = str(path)
    if k in _IMG:
        return _IMG[k]
    im = Image.open(path).convert("RGB")
    w, h = im.size; s = 224 / min(w, h)
    im = im.resize((max(224, round(w * s)), max(224, round(h * s))), Image.BICUBIC)
    w, h = im.size; l, t = (w - 224) // 2, (h - 224) // 2
    a = (np.asarray(im.crop((l, t, l + 224, t + 224)), dtype=np.float32) / 255.0 - MEAN) / STD
    x = a.transpose(2, 0, 1)[None].astype(np.float32)
    v = _norm(_M["vis"].run(None, {"pixel_values": x})[0][0])
    _IMG[k] = v
    return v


def text_vecs(texts):
    import numpy as np
    todo = [t for t in texts if t not in _TXT]
    if todo:
        enc = [_M["tok"].encode(t) for t in todo]
        ids = np.array([e[0] for e in enc], dtype=np.int64); mask = np.array([e[1] for e in enc], dtype=np.int64)
        out = _norm(_M["txt"].run(None, {"input_ids": ids, "attention_mask": mask})[0])
        for t, v in zip(todo, out):
            _TXT[t] = v
    return np.stack([_TXT[t] for t in texts])


def probs(path, labels):
    """Softmax over the labels (CLIP's own scale of 100). -> list of probabilities in the same order."""
    import numpy as np
    s = 100.0 * (text_vecs(labels) @ image_vec(path))
    e = np.exp(s - s.max())
    return list(e / e.sum())


def similarity(path, text):
    return float(text_vecs([text])[0] @ image_vec(path))


# ------------------------------------------------------------------ the checks
# What a post photo must never be. Each is weighed against ordinary travel / car / food photos, so a photo is only refused
# when the unwanted description clearly fits it best.
BAD = {
    "smoking": "a photo of a person smoking a cigarette, a cigar or a joint",
    "plant close-up": "a close-up photo of a single plant, leaves or a flower",
    "insect": "a close-up photo of an insect, a spider, a lizard or a frog",
    "drawing": "a drawing, a painting, an illustration, a cartoon or a map",
    "text": "a screenshot, a document, a page of text or a poster",
    "old photo": "an old black and white historical photograph",
    "gun": "a photo of a gun or a police officer",
    "car show": "a photo of cars on display at a motor show or car exhibition with crowds",
    "snow": "a photo of snow, ice or a cold winter street",
    "animal close-up": "a close-up photo of a bird, a chicken, a pigeon, a goat or another animal",
    "products": "a photo of packaged products, bags or jars on a shop shelf",
}
OK = [
    "a photo of a tropical beach with turquoise sea", "a photo of a waterfall in a forest", "a photo of a river in green hills",
    "a photo of a street in a Caribbean town", "a photo of people having fun on holiday", "a photo of a couple on vacation",
    "a photo of a family at the beach", "a photo of a modern car parked outside", "a photo of food on a plate",
    "a photo of mountains covered in forest", "a photo of a restaurant or a bar", "a photo of a musician playing guitar",
    "a portrait photo of a smiling person", "a photo of a hotel by the sea", "a photo of a road through green countryside",
    "a photo of cliffs by the sea at sunset", "a photo of a lighthouse", "a photo of a garden with flowers and trees",
    "a photo of birds in a garden", "a photo of boats in a harbour", "a photo of a city skyline", "a photo of a historic building",
    "a photo of people dancing at a party", "a photo of a market with fruit", "a photo of a swimming pool",
]
CAR_BAD = {   # car photos are judged against other car photos, so a shiny new car on its own is never mistaken for a showroom
    "gift bow": "a photo of a car decorated with a huge red ribbon bow tied on the bonnet as a gift",
    "showroom": "a photo of a car on display inside a car dealership showroom",
    "car show": "a photo of cars on display at a motor show with crowds of visitors",
    "taxi": "a photo of a taxi with company logos and a phone number printed on its doors",
    "crash": "a photo of a damaged, crashed or rusty car",
    "race": "a photo of a race car or rally car with stickers",
    "people": "a photo of a group of people standing in front of a car",
    "snow": "a photo of a car parked by piles of snow on a cold winter street",
    "foreign street": "a photo of a car parked on a grey street in a cold European or Russian city",
}
CAR_OK = [
    "a photo of a car parked in a driveway", "a photo of a car parked on paving stones", "a photo of a car under a carport",
    "a photo of a car in a car park", "a photo of a car parked on a city street", "a photo of a car driving on a road",
    "a photo of a white car", "a photo of a red car", "a photo of a grey car", "a photo of a black car", "a photo of a blue car",
    "a photo of a car in front of a house", "a photo of the front of a car with its number plate", "a photo of an SUV outdoors",
    "a photo of a minibus or van", "a photo of a car interior with seats", "a photo of a car on a plain background",
    "a photo of a car on a sunny tropical street with palm trees", "a photo of a car by the sea",
]
ALLOW = {  # a post about these may show them
    "animal close-up": r"\bbirds?\b|sanctuary|zoo|wildlife|animal|farm|dolphin|horse|crocodile|safari|parrot|hummingbird|doctor bird",
    "products": r"\bshop|store|market|souvenir|gift|craft",
    "plant close-up": r"garden|flower|plant|botan|orchid|nature|farm|coffee|fruit|herb|ackee|callaloo|leaf|tea",
    "insect": r"butterfl|insect|wildlife|nature|sanctuary",
    "car show": r"motor show|car show|expo",
}


def refuse(path, about="", car=False):
    """None when the photo is fine, else a short reason ('smoking', 'gift bow' ...). Never raises: when CLIP is not
    available the check is skipped (the other rules and the Gemini checks still apply)."""
    try:
        if not ready():
            return None
        bad = CAR_BAD if car else BAD
        labels = list(bad.values()) + (CAR_OK if car else OK)
        p = probs(path, labels)
        names = list(bad)
        i = max(range(len(labels)), key=lambda j: p[j])
        STATS["checked"] += 1
        snow = probs(path, ["a photo taken in winter with snow on the ground", "a photo taken in warm sunny weather without snow"])[0]
        if snow > 0.8:                                                  # Jamaica has no snow: a two-way question is far more reliable for this
            STATS["checked"] += 1; STATS["refused"] += 1; STATS["why"]["snow"] = STATS["why"].get("snow", 0) + 1
            return "snow"
        if i < len(names) and p[i] > (0.6 if car else 0.5):            # refused only when an unwanted description clearly fits best
            why = names[i]
            if ALLOW.get(why) and re.search(ALLOW[why], about or "", re.I):
                return None
            STATS["refused"] += 1; STATS["why"][why] = STATS["why"].get(why, 0) + 1
            return why
    except Exception as e:
        log.warning("CLIP check skipped: %s", e)
    return None


def best(paths, description, others=()):
    """Rank photos by how well they fit a description (e.g. 'a white sand beach with turquoise sea in Negril, Jamaica').
    Returns the paths sorted best first, with their scores."""
    if not ready() or not paths:
        return [(p, 0.0) for p in paths]
    try:
        out = []
        for p in paths:
            out.append((p, similarity(p, description)))
        return sorted(out, key=lambda x: -x[1])
    except Exception as e:
        log.warning("CLIP ranking skipped: %s", e)
        return [(p, 0.0) for p in paths]


def fits(path, description, rivals):
    """Does the photo fit the description better than every rival description? (e.g. 'cliff jumping at Rick's Cafe' vs
    'a city street', 'a restaurant interior'). True / False, or None when CLIP is not available."""
    try:
        if not ready():
            return None
        p = probs(path, [description] + list(rivals))
        return p[0] >= max(p[1:]) if rivals else True
    except Exception as e:
        log.warning("CLIP fit check skipped: %s", e)
        return None


def status():
    if not _M["tried"]:
        return ""
    if _M["vis"] is None:
        return "open-source photo checks (CLIP) not available this run"
    w = ", ".join(f"{k} {v}" for k, v in sorted(STATS["why"].items(), key=lambda kv: -kv[1]))
    return f"open-source photo checks (CLIP): {STATS['checked']} photos looked at, {STATS['refused']} left out" + (f" ({w})" if w else "")
