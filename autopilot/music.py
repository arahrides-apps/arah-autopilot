"""Music for Reels: the instrumentals in content/music/ (mp3/m4a). The eight that ship with the autopilot are original pieces made for
Arah Rides (no samples, no licence, no credit needed). Add your own and they join the rotation.

add_missing() puts a track under every Reel still to go out that has no sound; the picture is not touched. Reels in a row get different tracks.
Picture carousels stay silent: Instagram does not let tools attach sound to them."""
import os, json, re, random, logging
from pathlib import Path
from .config import ROOT

log = logging.getLogger("music")
OWN = ROOT / "content" / "music"
CACHE = ROOT / "cache" / "music"
META = CACHE / "tracks.json"

def _meta():
    try: return json.loads(META.read_text())
    except Exception: return {}

def _save(m):
    CACHE.mkdir(parents=True, exist_ok=True); META.write_text(json.dumps(m, indent=1))


def tracks():
    """[(path, credit or None)]: your own tracks first, then the downloaded ones."""
    own = sorted(OWN.glob("*.mp3")) + sorted(OWN.glob("*.m4a")) if OWN.exists() else []
    out = [(p, None) for p in own]
    for k, v in _meta().items():
        p = CACHE / v["file"]
        if p.exists():
            credit = None if v["license"] in ("cc0", "pdm") else f"🎵 Music: {v['title']} by {v['creator']} (CC BY)"
            out.append((p, credit))
    return out

def pick(seed, used_today=()):
    t = [x for x in tracks() if str(x[0]) not in used_today] or tracks()
    return t[seed % len(t)] if t else (None, None)


def _probe(f):
    """-> (seconds, has sound)"""
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(f)], capture_output=True, text=True, timeout=60)
    j = json.loads(r.stdout or "{}")
    return float((j.get("format") or {}).get("duration") or 0), any(x.get("codec_type") == "audio" for x in j.get("streams") or [])

def lay(video, track, start=0.0, sfx=()):
    """Puts the track (and the template's sound effects: [[second, name, volume], ...]) under the video: soft start, fade at the end.
    The video itself is copied, not re-encoded."""
    import subprocess
    video = Path(video); secs, _s = _probe(video); tmp = video.with_name(video.stem + "_music.mp4")
    if secs < 1:
        raise RuntimeError("the video cannot be read")
    fx = [(t, OWN / "sfx" / f"{k}.mp3", v) for t, k, v in sfx if (OWN / "sfx" / f"{k}.mp3").exists()]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-stream_loop", "-1", "-ss", f"{start:.2f}", "-i", str(track)]
    f = [f"[1:a]aresample=44100,volume={0.8 if fx else 1.0},atrim=0:{secs:.2f}[m]"]
    for i, (t, p, v) in enumerate(fx):
        cmd += ["-i", str(p)]; f.append(f"[{i + 2}:a]aresample=44100,aformat=channel_layouts=stereo,volume={v * 0.75:.2f},adelay={max(0, int(t * 1000))}:all=1[e{i}]")
    f.append("[m]" + "".join(f"[e{i}]" for i in range(len(fx))) + f"amix=inputs={len(fx) + 1}:normalize=0:duration=first,alimiter=limit=0.9:level=disabled,afade=t=in:d=0.05,afade=t=out:st={max(0, secs - 0.9):.2f}:d=0.9[a]")
    subprocess.run(cmd + ["-filter_complex", ";".join(f), "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-t", f"{secs:.2f}", "-movflags", "+faststart", str(tmp)],
                   check=True, timeout=180)
    if not _probe(tmp)[1]:
        tmp.unlink(missing_ok=True); raise RuntimeError("no sound in the result")
    tmp.replace(video)

def _note(p, track):
    p["music"] = track.stem
    p["flags"] = [f.replace(", add a trending sound in the Instagram app", "") for f in p.get("flags", []) if not f.startswith(("No music on this Reel", "Music:"))]
    p["flags"].append(f"Music: {track.stem.replace('_', ' ').title()} (original instrumental, no licence or credit needed)")
    if p.get("reel_kind"):
        p["reel_kind"] = p["reel_kind"].replace(", add a trending sound in the Instagram app", "")

def add_missing(now):
    """Every Reel that has not gone out yet and has no sound gets a track. -> notes"""
    from . import queue as Q
    own = [p for p, _c in tracks() if p.parent == OWN]
    if not own:
        return ["Music: no tracks in content/music, so Reels stay silent"]
    pub = Q.published(); days = sorted((Q.DOCS / "queue").glob("*.json")); last = {}; n = 0; notes = []; idx = Q.DOCS / "index.json"
    ix = json.loads(idx.read_text()) if idx.exists() else {"posts": []}; shown = {p["id"]: p for p in ix.get("posts", [])}
    for f in days[-30:]:
        raw = json.loads(f.read_text()); posts = raw if isinstance(raw, list) else raw["posts"]; changed = False
        for p in sorted(posts, key=lambda x: x["slot"]):
            if p.get("music"):
                last[p["music"]] = p["slot"]
            if not p.get("reel") or p.get("music") or p["id"] in pub or p["slot"][:10] < str(now.date()):
                continue
            vid = Q.DOCS / p["reel"]
            try:
                if not vid.exists() or _probe(vid)[1]:           # your own voice or sound is never covered
                    continue
                t = min(own, key=lambda x: (last.get(x.stem, ""), x.stem)); lay(vid, t, 8.0 * (n % 3), p.get("sfx") or ())
            except Exception as e:
                notes.append(f"Music for {p['id']} failed, it stays silent: {str(e)[:120]}"); continue
            last[t.stem] = p["slot"]; n += 1; changed = True; _note(p, t)
            if p["id"] in shown: _note(shown[p["id"]], t)
        if changed:
            f.write_text(json.dumps(raw, indent=1, ensure_ascii=False))
    if n:
        idx.write_text(json.dumps(ix, indent=1, ensure_ascii=False))
    return notes + [f"Music added to {n} Reel(s)"]
