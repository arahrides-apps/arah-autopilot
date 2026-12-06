"""Your own footage, edited for you (the "shoot, and Claude cuts" step from the video).

Put phone clips in the Drive folder "Raw Footage" (inside the Arah Drive folder the autopilot already reads): you talking to camera,
a pickup at the airport, a drive along the coast, a car walk-around. Every evening the "Edit my footage" workflow:
  1. cuts the pauses and dead air (from Whisper's word timings, so it never cuts a word in half),
  2. writes word-by-word captions in the house style (content/reel_style.yaml: key word in gold italic),
  3. lays music under your voice (quiet under talking, full on scenery clips) and adds the Arah end card,
  4. saves the edit in docs/footage/. The next draft puts it in a prime slot (20:00, then 11:00) as a Reel for you to approve.
Whisper (faster-whisper) is free and runs on GitHub's computer. Without it the pauses are cut from the sound level and no captions are added.
"""
import json, logging, os, re, shutil, subprocess, tempfile
from pathlib import Path

from .config import ROOT

log = logging.getLogger("autopilot")
DOCS = ROOT / "docs"
DIR = DOCS / "footage"
READY = DIR / "ready.json"
W, H, FPS = 1080, 1920, 30


def drive_download(fid, dest):
    """The whole Drive file, sound included."""
    try:
        from googleapiclient.http import MediaIoBaseDownload
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        from .config import load as _load
        c = _load()["sources"]["drive"]
        creds = service_account.Credentials.from_service_account_info(json.loads(os.environ[c["service_account_env"]]),
                                                                       scopes=["https://www.googleapis.com/auth/drive.readonly"])
        s = build("drive", "v3", credentials=creds, cache_discovery=False)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as fh:
            dl = MediaIoBaseDownload(fh, s.files().get_media(fileId=fid, supportsAllDrives=True), chunksize=8 << 20)
            done = False
            while not done:
                _, done = dl.next_chunk()
        return Path(dest).stat().st_size > 10_000
    except Exception as e:
        log.warning("Drive download failed for %s: %s", fid, e)
        return False


def _run(cmd, cwd=None, timeout=900):
    subprocess.run(cmd, check=True, timeout=timeout, cwd=cwd)


def probe(path):
    """-> (duration seconds, has sound)"""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
                         capture_output=True, text=True, timeout=60).stdout
    j = json.loads(out or "{}")
    dur = float((j.get("format") or {}).get("duration") or 0)
    return dur, any(s.get("codec_type") == "audio" for s in j.get("streams", []))


def normalize(src, dst, max_s):
    """Phone clip (mov, HEVC, landscape or portrait) -> 1080x1920, 30 fps, H.264, sound kept (silent track added if it has none)."""
    dur, snd = probe(src)
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS}"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src)]
    if not snd:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd += ["-t", f"{min(dur or max_s, max_s):.2f}", "-vf", vf, "-map", "0:v:0", "-map", "0:a:0" if snd else "1:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", str(dst)]
    _run(cmd)
    return probe(dst)[0], snd


_WHISPER = [None]

def transcribe(path, model="small"):
    """-> [{"w": word, "s": start, "e": end}] from Whisper, [] when nobody talks, None when Whisper is not installed."""
    try:
        from faster_whisper import WhisperModel
    except Exception:
        return None
    try:
        if _WHISPER[0] is None:
            _WHISPER[0] = WhisperModel(model, device="cpu", compute_type="int8")
        segs, _info = _WHISPER[0].transcribe(str(path), word_timestamps=True, vad_filter=True, beam_size=1)
        words = []
        for sg in segs:
            for w in (sg.words or []):
                t = w.word.strip()
                if t:
                    words.append({"w": t, "s": float(w.start), "e": float(w.end)})
        return words
    except Exception as e:
        log.warning("Whisper failed: %s", e)
        return None


def silences(path, noise="-32dB", d=0.45):
    """-> [(start, end)] of quiet stretches, from ffmpeg's silencedetect."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", f"silencedetect=noise={noise}:d={d}", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300)
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return list(zip(st, en + [None] * (len(st) - len(en))))


def keep_segments(words, dur, gap=0.35, pad=0.12, quiet=None):
    """The parts to keep. With words: everything from just before the first word to just after the last, minus every pause longer
    than `gap`. Without words: everything minus long quiet stretches (`quiet` from silences())."""
    segs = []
    if words:
        a = max(0.0, words[0]["s"] - pad); last = words[0]
        for w in words[1:]:
            if w["s"] - last["e"] > gap:
                segs.append((a, min(dur, last["e"] + pad))); a = max(0.0, w["s"] - pad)
            last = w
        segs.append((a, min(dur, last["e"] + pad + 0.15)))
    elif quiet:
        t = 0.0
        for s, e in quiet:
            e = dur if e is None else e
            if s - t > 0.3:
                segs.append((t, s + pad))
            t = max(t, e - pad)
        if dur - t > 0.3:
            segs.append((t, dur))
    segs = [(round(a, 3), round(b, 3)) for a, b in segs if b - a > 0.2]
    return segs or [(0.0, dur)]


def retime(words, segs):
    """Word times on the cut timeline."""
    out, shift = [], 0.0
    for a, b in segs:
        for w in words:
            if w["s"] >= a - 0.01 and w["e"] <= b + 0.01:
                out.append({"w": w["w"], "s": max(0.0, w["s"] - a + shift), "e": w["e"] - a + shift})
        shift += b - a
    return out


def cut(src, dst, segs):
    if len(segs) == 1:
        a, b = segs[0]
        _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{a:.3f}", "-i", str(src), "-t", f"{b - a:.3f}", "-c:v", "libx264", "-preset", "veryfast",
              "-crf", "18", "-c:a", "aac", str(dst)])
        return
    f = []
    for i, (a, b) in enumerate(segs):
        f.append(f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={max(0, b - a - 0.03):.3f}:d=0.03[a{i}]")
    f.append("".join(f"[v{i}][a{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[v][a]")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter_complex", ";".join(f), "-map", "[v]", "-map", "[a]",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", str(dst)])


def _ass_color(hexc):
    h = hexc.lstrip("#").upper()
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}&"


def _ass_time(t):
    t = max(0.0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _ass_text(t):
    return t.replace("\\", "").replace("{", "(").replace("}", ")")


def captions_ass(words, st, path, hook=None, total=None):
    """Word-by-word captions in the house style: a few words at a time, the key word in the accent colour and italic accent font,
    each group popping in. The hook sits at the top for the first 2.5 s."""
    from .reelstyle import key_word
    c, fn = st["caption"], st["fonts"]
    white, acc, dark = _ass_color(c["color"]), _ass_color(c["accent"]), _ass_color(c["dark"])
    size = int(c["size"] * 1.05)
    n = c["words_per_caption"]
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
             "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             f"Style: Cap,{fn['main']},{size},{white},{white},&H00000000&,&H80000000&,1,0,0,0,100,100,0,0,1,5,3,5,90,90,0,1",
             f"Style: Hook,{fn['main']},{int(c['size_hook'] * 0.8)},{white},{white},&H00000000&,&H66000000&,1,0,0,0,100,100,0,0,1,5,2,8,80,80,260,1",
             "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= n or re.search(r"[.!?,;:]$", w["w"]):
            groups.append(cur); cur = []
    if cur:
        groups.append(cur)
    for gi, g in enumerate(groups):
        s = g[0]["s"]
        e = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else g[-1]["e"] + 0.4
        e = min(e, g[-1]["e"] + 0.9)
        toks = [re.sub(r"[.,;:]$", "", x["w"]) for x in g]
        k = key_word(toks)
        parts = []
        for i, t in enumerate(toks):
            t = _ass_text(t.upper() if c["look"] == "box" else t)
            if i == k and c["look"] == "gold_word":
                parts.append(r"{\fn" + fn["accent"] + r"\i1\c" + acc + "}" + t + r"{\fn" + fn["main"] + r"\i0\c" + white + "}")
            elif i == k:
                parts.append(r"{\3c" + acc + r"\c" + dark + r"\bord14}" + t + r"{\3c&H00000000&\c" + white + r"\bord5}")
            else:
                parts.append(t)
        pop = r"{\pos(540,1180)\fscx82\fscy82\t(0,140,\fscx104\fscy104)\t(140,220,\fscx100\fscy100)\fad(60,40)}"
        lines.append(f"Dialogue: 1,{_ass_time(s)},{_ass_time(e)},Cap,,0,0,0,," + pop + " ".join(parts))
    if hook:
        hw = hook.split(); k = key_word(hw)
        ht = " ".join((r"{\fn" + fn["accent"] + r"\i1\c" + acc + "}" + _ass_text(t) + r"{\fn" + fn["main"] + r"\i0\c" + white + "}")
                      if i == k and c["look"] == "gold_word" else _ass_text(t) for i, t in enumerate(hw))
        lines.append(f"Dialogue: 2,{_ass_time(0)},{_ass_time(min(2.5, total or 2.5))},Hook,,0,0,0,," + r"{\fad(0,250)}" + ht)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


HOOK_PROMPT = """This is a short video filmed by Arah Rides, a car rental marketplace in Jamaica (book at arahrides.com or with Winston on WhatsApp).
{what}
Write JSON only: {{"hook": "<the line on screen for the first 2 seconds: at most 7 words, makes people stop scrolling, true to the video>",
"caption": "<Instagram caption: 2 to 4 short lines in a warm, local voice, no hashtags, no prices you were not told>",
"topic": "<3 to 6 words: what the video is about>"}}
Never mention smoking. Never say 'exact car' (customers choose the car they want to drive)."""

def _write_copy(words, frame):
    from . import vision as V
    said = " ".join(w["w"] for w in words or [])
    what = f'What is said in it: "{said[:1500]}"' if said else "Nobody talks in it; this is a frame from it."
    try:
        if V.ai_on():
            parts = ([frame.read_bytes()] if (frame and not said) else []) + [HOOK_PROMPT.format(what=what)]
            txt = V.ask(parts, 500) or ""
            m = re.search(r"\{.*\}", txt, re.S)
            if m:
                j = json.loads(m.group(0))
                return str(j.get("hook", ""))[:60].strip(), str(j.get("caption", ""))[:900].strip(), str(j.get("topic", ""))[:60]
    except Exception as e:
        log.warning("footage copy: %s", e)
    first = re.split(r"(?<=[.!?])\s", said)[0] if said else ""
    hook = re.sub(r"[,;:\-]+$", "", " ".join(first.split()[:7])) if first else "Jamaica, your way."
    return hook, (said[:300] + ("…" if len(said) > 300 else "")) if said else "Jamaica, your way.", ""


def edit(src, out, seed=0, fcfg=None):
    """Raw phone clip -> finished 9:16 Reel. -> dict with the facts for the post."""
    from . import reelstyle
    st = reelstyle.load(fresh=True)
    fcfg = fcfg or {}
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="cut_"))
    norm = work / "norm.mp4"
    dur, snd = normalize(src, norm, fcfg.get("max_seconds", 90))
    words = transcribe(norm, fcfg.get("whisper_model", "small")) if snd else []
    talking = bool(words) and len(words) >= 4
    if talking:
        segs = keep_segments(words, dur, gap=st["pacing"]["cut_pauses_over"])
    elif words is None and snd:                              # no Whisper: cut long quiet stretches by the sound level
        segs = keep_segments(None, dur, quiet=silences(norm))
        if sum(b - a for a, b in segs) < 0.5 * dur:          # mostly "quiet" = scenery with soft sound: keep it whole
            segs = [(0.0, dur)]
    else:
        segs = [(0.0, dur)]
    if not talking:                                          # scenery: the best 12-15 s
        segs = [(segs[0][0], min(segs[0][0] + fcfg.get("broll_seconds", 14), dur))]
    cutf = work / "cut.mp4"
    cut(norm, cutf, segs)
    cdur = probe(cutf)[0]
    w2 = retime(words, segs) if talking else []
    frame = work / "cover.jpg"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{min(0.6, cdur / 3):.2f}", "-i", str(cutf), "-frames:v", "1", "-q:v", "2", str(frame)])
    hook, caption, topic = _write_copy(words if talking else [], frame)
    ass = captions_ass(w2, st, work / "caps.ass", hook=hook, total=cdur)
    end = work / "end.png"
    try:
        from . import promo_art as A
        A.render_reel_end(hook if len(hook) <= 48 else hook[:46].rsplit(" ", 1)[0] + "…", "Choose the car you want to drive.", end)
    except Exception as e:
        log.warning("end card failed: %s", e); end = None
    try:
        from . import music as M
        music, credit = M.pick(seed)
    except Exception:
        music, credit = None, None
    ed = 2.0 if end else 0.0
    total = cdur + ed - (0.25 if end else 0)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", "cut.mp4"]
    if end:
        cmd += ["-loop", "1", "-t", f"{ed:.2f}", "-framerate", str(FPS), "-i", "end.png"]
    if music:
        cmd += ["-ss", "8", "-i", str(Path(music).resolve())]
    fc = [f"[0:v]ass=caps.ass,fps={FPS},format=yuv420p,setsar=1,settb=AVTB,setpts=PTS-STARTPTS[m]"]
    if end:
        fc.append(f"[1:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},format=yuv420p,settb=AVTB,setpts=PTS-STARTPTS[e]")
        fc.append(f"[m][e]xfade=transition=fade:duration=0.25:offset={cdur - 0.25:.2f}[v]")
    else:
        fc.append("[m]null[v]")
    voice = 1.0 if talking else 0.3
    fc.append(f"[0:a]volume={voice},apad=whole_dur={total:.2f}[va]")
    if music:
        mi = 2 if end else 1
        mv = st["music"]["under_voice"] if talking else st["music"]["alone"]
        fc.append(f"[{mi}:a]volume={mv},atrim=0:{total:.2f},afade=t=in:d=0.5,afade=t=out:st={max(0, total - 1.2):.2f}:d=1.2[ma]")
        fc.append("[va][ma]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        fc.append("[va]anull[a]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-maxrate", "7M", "-bufsize", "14M", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out.resolve())]
    _run(cmd, cwd=work)
    cover = out.with_suffix(".jpg")
    shutil.copy(frame, cover)
    shutil.rmtree(work, ignore_errors=True)
    return {"video": str(out.relative_to(DOCS)) if str(out).startswith(str(DOCS)) else str(out),
            "cover": str(cover.relative_to(DOCS)) if str(cover).startswith(str(DOCS)) else str(cover),
            "hook": hook, "caption": caption, "topic": topic, "talking": talking, "seconds": round(total, 1),
            "cut_seconds": round(dur - cdur, 1) if talking else 0, "captions": bool(w2), "whisper": words is not None,
            "music_credit": credit if music else None, "transcript": " ".join(w["w"] for w in words or [])[:2000]}


def _load():
    try:
        return json.loads(READY.read_text())
    except Exception:
        return []

def _in_queue():
    used = set()
    for f in (DOCS / "queue").glob("*.json"):
        try:
            d = json.loads(f.read_text())
            for p in d.get("posts", d) if isinstance(d, dict) else d:
                if p.get("footage"):
                    used.add(p["footage"])
        except Exception:
            pass
    return used

def ready():
    """Edits that are not in a post yet, oldest first."""
    used = _in_queue()
    return [e for e in _load() if e.get("id") not in used and (DOCS / e.get("video", "")).exists()]


def run(cfg):
    """Edits every new clip in the Drive folder "Raw Footage". -> summary line."""
    from . import webvideo as WV, config as C
    fcfg = cfg.get("footage") or {}
    if not fcfg.get("enabled", True):
        return "Footage editing is off (footage: enabled: false)."
    WV._own_list()
    done = _load(); seen = {e["id"] for e in done}
    todo = [h for h in WV.RAW if h["drive"] not in seen and h.get("size", 0) <= fcfg.get("max_mb", 400) << 20][:fcfg.get("per_run", 4)]
    if not WV.RAW:
        return "No clips in the Drive folder 'Raw Footage' yet."
    if not todo:
        return f"Raw Footage: all {len(WV.RAW)} clip(s) already edited."
    made = []
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="raw_"))
    for i, h in enumerate(todo):
        if C.out_of_time(margin=240):
            break
        src = tmp / ("src" + Path(h["name"]).suffix.lower())
        if not drive_download(h["drive"], src):
            continue
        try:
            info = edit(src, DIR / f"{h['drive']}.mp4", seed=i + len(done), fcfg=fcfg)
            info.update(id=h["drive"], name=h["name"], folder=h.get("folder", ""))
            import datetime as dt
            info["made"] = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
            done.append(info); made.append(info)
            READY.write_text(json.dumps(done, indent=1))
        except Exception as e:
            log.warning("could not edit %s: %s", h["name"], e)
        finally:
            src.unlink(missing_ok=True)
    shutil.rmtree(tmp, ignore_errors=True)
    if not made:
        return "Raw Footage: no clip could be edited this time."
    return f"Edited {len(made)} clip(s) from Raw Footage: " + "; ".join(f"{m['name']} ({m['seconds']}s, {'captions' if m['captions'] else 'no captions'})" for m in made)
