"""Hook Reels: built from the post's real photos, not its slides.

How they are made (all open source, no paid video service):
  - camera moves: every photo gets a smooth, eased push-in / pull-out / pan rendered frame by frame with OpenCV (sub-pixel
    precise, so no shaking like ffmpeg's zoompan), then encoded with ffmpeg
  - captions: designed in HTML and animated word by word (each word rises and pops in, the punchline in a yellow box),
    captured frame by frame in the headless Chrome the posts are already rendered with, then laid over the video
  - text stays inside Instagram's safe area (clear of the name / caption block at the bottom and the buttons on the right)

What makes them stop the scroll (the patterns that do well on Reels right now):
  - a hook line on screen in the first second, bigger than everything else
  - fast cuts (about 1.3 s a shot) with movement on every shot: push in, pull out, pan
  - one short caption per shot that pops in (slides up and fades in), in the bold boxed style people know from Reels/TikTok
  - punchy transitions (white flash, slide, zoom) instead of slow crossfades
  - a clean end card with the call to action, held long enough to read
  - music when you add tracks to content/music/ (Instagram's own trending sounds cannot be attached through the posting API)
"""
from pathlib import Path
import html as H, re, subprocess, random, datetime as dt
from .config import ROOT

FPS = 30
W, HH = 1080, 1920
Y, K, C = "#E8A93A", "#1A1F1C", "#FFFFFF"
MUSIC = ROOT / "content" / "music"

def _clean(t, n=60):
    t = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", str(t or "")).strip()
    t = re.sub(r"\s+", " ", t)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"

def _brand():
    from . import templates as T
    hl = T.holiday_src()
    logo = f"<img src='{hl}' style='width:120px;display:block;margin:0 auto 10px;filter:drop-shadow(0 6px 14px rgba(0,0,0,.4))'>" if hl else ""
    return f"<div class=brand style='top:{70 if hl else 150}px'>{logo}ARAHRIDES.COM</div>"

CAP_TOP_HOOK, CAP_TOP = 600, 1010          # inside Instagram's safe area (its own name / caption / buttons cover the bottom ~400 px)
CAP_H = 560                                 # height of the animated caption band
STEP, POP = 0.07, 0.26                      # a new word every 0.07 s; each word takes 0.26 s to land

def _st():
    from . import reelstyle
    return reelstyle.load()

def _fonts():
    f = _st()["fonts"]
    return (f"'{f['main']}','Poppins','Inter','Arial Black',sans-serif", f"'{f['accent']}','Playfair Display','DejaVu Serif',Georgia,serif")

def _words_html(text, hook):
    """The house style (content/reel_style.yaml): gold_word = the one word that carries the line in gold italic serif;
    box = the last two words in a gold box."""
    st = _st()["caption"]
    words = H.escape(text).split(" ")
    if st["look"] == "gold_word" and len(words) > 1:
        from .reelstyle import key_word
        k = key_word(H.unescape(text).split(" "))
        spans = [f"<span class='w acc'>{w}</span>" if i == k else f"<span class=w>{w}</span>" for i, w in enumerate(words)]
    else:
        cut = max(1, len(words) - 2)            # the last two words are the punchline: yellow box, like the bold caption templates on Reels
        spans = [f"<span class=w>{w}</span>" for w in words[:cut]]
        if len(words) > 1:
            spans.append("<span class='w hl'>" + " ".join(words[cut:]) + "</span>")
    size = st["size_hook"] if hook else st["size"]
    if len(text) > 34: size = int(size * 0.86)
    return " ".join(spans), size

def _caption_html(text, hook, idx, total):
    """Animated caption band (transparent): words rise into place one after another. window.setT(t) poses it at time t."""
    body, size = _words_html(text, hook)
    cs = _st()["caption"]; C, Y, K = cs["color"], cs["accent"], cs["dark"]; STEP = cs["word_step"]; fm, fa = _fonts()
    return f"""<!doctype html><html><head><meta charset=utf-8><style>*{{margin:0;box-sizing:border-box}}
body{{width:{W}px;height:{CAP_H}px;background:transparent;font-family:{fm};position:relative;overflow:hidden}}
.acc{{color:{Y};font-family:{fa};font-style:italic;font-weight:700;letter-spacing:0}}
.cap{{position:absolute;left:90px;right:90px;top:50%;transform:translateY(-50%);text-align:center;color:{C};font-weight:800;font-size:{size}px;line-height:1.12;letter-spacing:-1px;
 text-shadow:0 3px 0 rgba(0,0,0,.55),0 0 2px rgba(0,0,0,.6),0 0 24px rgba(0,0,0,.65),0 0 60px rgba(0,0,0,.35)}}
.w{{display:inline-block;opacity:0;will-change:transform}}
.hl{{color:{K};background:{Y};text-shadow:none;padding:2px 18px 6px;border-radius:18px;margin-top:8px}}
</style></head><body><div class=cap>{body}</div>
<script>window.setT=function(t){{document.querySelectorAll('.w').forEach(function(el,i){{
 var q=Math.min(1,Math.max(0,(t-i*{STEP})/{POP})); var e=1-Math.pow(1-q,3);
 var o=q<1?1+2.4*Math.pow(q-1,3)+1.4*Math.pow(q-1,2):1;
 el.style.opacity=Math.min(1,q*1.6); el.style.transform='translateY('+((1-e)*46)+'px) scale('+(0.82+0.18*o)+')';}});}};window.setT(0);</script>
</body></html>"""

def _frame_html(hook, idx, total):
    """Static layer of a shot (transparent): soft shade behind the caption, the brand line, and the progress dots."""
    top = CAP_TOP_HOOK if hook else CAP_TOP
    dots = "" if hook else "".join(f"<i class='{'on' if i == idx else ''}'></i>" for i in range(total))
    return f"""<!doctype html><html><head><meta charset=utf-8><style>*{{margin:0;box-sizing:border-box}}
body{{width:{W}px;height:{HH}px;background:transparent;font-family:'Poppins','Inter','Arial Black',sans-serif;position:relative;overflow:hidden}}
.shade{{position:absolute;left:0;right:0;top:{top - 220}px;height:{CAP_H + 440}px;background:radial-gradient(ellipse at 50% 50%,rgba(0,0,0,.52),rgba(0,0,0,0) 70%)}}
.top{{position:absolute;left:0;right:0;top:0;height:360px;background:linear-gradient(180deg,rgba(0,0,0,.35),rgba(0,0,0,0))}}
.brand{{position:absolute;left:0;right:0;top:150px;text-align:center;color:{C};font-weight:800;font-size:34px;letter-spacing:6px;text-shadow:0 3px 12px rgba(0,0,0,.6)}}
.dots{{position:absolute;left:0;right:0;top:{top + CAP_H + 30}px;display:flex;gap:14px;justify-content:center}}
.dots i{{width:16px;height:16px;border-radius:50%;background:rgba(255,255,255,.5)}}.dots i.on{{background:{Y};width:46px;border-radius:10px}}
</style></head><body><div class=top></div><div class=shade></div>{_brand()}<div class=dots>{dots}</div></body></html>"""

def render_captions(lines, outdir):
    """-> list of (static layer png, animated caption frame pattern, frame count, y position) per line."""
    from .render import page
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True); out = []
    pg = page(W, HH); pc = page(W, CAP_H)
    try:
        for i, t in enumerate(lines):
            hook = i == 0
            f = outdir / f"frame_{i}.png"
            pg.set_content(_frame_html(hook, i - 1, len(lines) - 1)); pg.wait_for_timeout(60)
            pg.screenshot(path=str(f), omit_background=True)
            pc.set_content(_caption_html(t, hook, i - 1, len(lines) - 1)); pc.wait_for_timeout(80)
            n_words = len(t.split())
            anim = min(1.1, (n_words - 1) * _st()["caption"]["word_step"] + POP)               # every word has landed by then
            frames = max(2, int(anim * FPS) + 2)
            for k in range(frames):
                pc.evaluate(f"window.setT({k / FPS:.4f})")
                pc.screenshot(path=str(outdir / f"cap_{i}_{k:03d}.png"), omit_background=True)
            out.append((f, str(outdir / f"cap_{i}_%03d.png"), frames, CAP_TOP_HOOK if hook else CAP_TOP))
    finally:
        pg.close(); pc.close()
    return out

# ---- camera moves: rendered with OpenCV, eased, sub-pixel smooth
KB = [  # (zoom from, zoom to, x from, x to, y from, y to): x / y = where the frame sits in the room the zoom leaves (0 left/top, 1 right/bottom)
    (1.00, 1.16, .5, .5, .5, .45),        # push in
    (1.16, 1.00, .5, .5, .45, .5),        # pull out
    (1.14, 1.14, .12, .88, .5, .5),       # pan right
    (1.14, 1.14, .88, .12, .5, .5),       # pan left
    (1.10, 1.14, .5, .5, .85, .25),       # tilt up
]

def _ease(t):
    import math
    return 0.5 - 0.5 * math.cos(math.pi * t)          # slow start, slow finish: the move feels like a camera, not a slideshow

def kb_shot(photo, out, dur, move, fps=None):
    """One photo -> a smooth moving shot (mp4, 1080x1920)."""
    import cv2, numpy as np
    fps = fps or FPS
    im = cv2.imread(str(photo), cv2.IMREAD_COLOR)
    if im is None:
        from PIL import Image
        im = cv2.cvtColor(np.asarray(Image.open(photo).convert("RGB")), cv2.COLOR_RGB2BGR)
    h, w = im.shape[:2]
    ar = W / HH
    cw, ch = (h * ar, h) if w / h > ar else (w, w / ar)       # the 9:16 window that covers the photo
    k = (W * 1.25) / cw                                        # work at 1.25x the output size: sharp, and fast
    if k < 1:
        im = cv2.resize(im, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA)
        h, w = im.shape[:2]; cw, ch = cw * k, ch * k
    z0, z1, x0, x1, y0, y1 = move
    n = max(2, int(round(dur * fps)))
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{HH}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(out)]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(n):
            t = _ease(f / (n - 1))
            z = z0 + (z1 - z0) * t
            ww, hh = cw / z, ch / z
            left = (w - ww) * (x0 + (x1 - x0) * t)
            top = (h - hh) * (y0 + (y1 - y0) * t)
            sx, sy = W / ww, HH / hh
            M = np.float32([[sx, 0, -left * sx], [0, sy, -top * sy]])
            pr.stdin.write(cv2.warpAffine(im, M, (W, HH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).tobytes())
    finally:
        pr.stdin.close(); pr.wait(timeout=300)
    if pr.returncode != 0:
        raise RuntimeError("ffmpeg could not encode the camera move")
    return out

TRANS = ["fadeblack", "slideleft", "smoothup", "slideright", "fade", "smoothleft"]      # clean cuts (no white flashes or circle wipes)

DEFER = None        # a list while add_reels collects Reels: their ffmpeg jobs then run 3-4 at a time instead of one by one

def run_deferred(jobs, workers=None):
    """Run collected ffmpeg jobs in parallel. Returns the set of outputs that failed."""
    import os
    from concurrent.futures import ThreadPoolExecutor
    workers = workers or max(2, min(4, (os.cpu_count() or 2)))
    def one(job):
        cmd, out = job
        try:
            subprocess.run(cmd, check=True, timeout=600); return None
        except Exception:
            return str(out)
    with ThreadPoolExecutor(workers) as ex:
        return {r for r in ex.map(one, jobs) if r}

def pick_music(seed):
    tracks = sorted(MUSIC.glob("*.mp3")) + sorted(MUSIC.glob("*.m4a")) if MUSIC.exists() else []
    return tracks[seed % len(tracks)] if tracks else None

BPM = 120                     # cuts land on a 120 BPM beat grid (0.5 s): most trending Reel sounds sit at 100-130 BPM, so they line up when you add one in the app
BEAT = 60 / BPM

def make_hook_reel(photos, lines, end_img, out, seed=0, hook_s=None, beat_s=None, end_s=None, T=0.2, max_shots=5):
    """7-10 second Reel that loops: hook (1.5 s) + up to 4 fast shots (1 s each, video clips 2 s) + end card (2 s) whose background
    is the opening shot, so when Instagram replays it the loop is seamless and people watch twice.
    photos: real photo files or video clips. lines: [hook, caption 1, caption 2, ...] (one per shot). end_img: the branded end card."""
    pc = _st()["pacing"]; beat = 60 / pc["bpm"]                    # pacing from the house style (content/reel_style.yaml)
    hook_s = hook_s or pc["hook_beats"] * beat; beat_s = beat_s or pc["shot_beats"] * beat; end_s = end_s or pc["end_beats"] * beat
    TRANS = _st()["transitions"]
    n = min(len(photos), len(lines), max_shots)
    photos, lines = [Path(p) for p in photos[:n]], [_clean(l) for l in lines[:n]]
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    caps = render_captions(lines, out.parent / (out.stem + "_caps"))
    rng = random.Random(seed)
    durs = [hook_s + T] + [beat_s + T] * (n - 1) + [end_s + T]          # + T: the crossfade overlap, so every cut lands exactly on the beat
    isvid = [p.suffix.lower() in (".mp4", ".mov", ".webm") for p in photos]
    for i in range(n):
        if isvid[i]:
            durs[i] = max(durs[i], pc["clip_beats"] * beat + T)    # a real clip gets 2 s (4 beats)
    moves = KB[1:]; rng.shuffle(moves); moves = [KB[0]] + moves      # the hook always pushes in
    shots = {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:                             # the camera moves are rendered side by side
        futs = {i: ex.submit(kb_shot, photos[i], out.parent / f"{out.stem}_shot{i}.mp4", durs[i] + 0.1, moves[i % len(moves)])
                for i in range(n) if not isvid[i]}
        for i, fu in futs.items():
            shots[i] = fu.result()
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for i in range(n):
        if isvid[i]:
            cmd += ["-ss", "0.5", "-t", f"{durs[i]:.2f}", "-i", str(photos[i])]
        else:
            cmd += ["-i", str(shots[i])]
    for i in range(n):
        cmd += ["-loop", "1", "-t", f"{durs[i]:.2f}", "-framerate", str(FPS), "-i", str(caps[i][0])]
    for i in range(n):
        cmd += ["-framerate", str(FPS), "-i", caps[i][1]]
    cmd += ["-loop", "1", "-t", f"{durs[-1]:.2f}", "-framerate", str(FPS), "-i", str(end_img)]
    bg = out.parent / (out.stem + "_loopbg.jpg")                     # the opening shot, blurred, behind the end card: the replay flows straight back into it
    if isvid[0]:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.6", "-i", str(photos[0]), "-frames:v", "1", str(bg)], timeout=60)
    else:
        bg = photos[0]
    if not Path(bg).exists():
        bg = end_img
    cmd += ["-loop", "1", "-t", f"{durs[-1]:.2f}", "-framerate", str(FPS), "-i", str(bg)]
    try:
        music, credit = None, None                          # the track is laid under the finished Reel afterwards (music.add_missing)
    except Exception:
        music, credit = pick_music(seed), None
    if music:
        cmd += ["-ss", "12", "-i", str(music)]                  # skip the slow intro: start where the beat is going
    f = []
    for i in range(n):
        if isvid[i]:                                         # a real video clip: fill the frame, keep its own motion
            f.append(f"[{i}:v]fps={FPS},scale={W}:{HH}:force_original_aspect_ratio=increase,crop={W}:{HH},setsar=1,eq=contrast=1.05:saturation=1.1,"
                     f"tpad=stop_mode=clone:stop_duration=3,trim=duration={durs[i]:.2f},setpts=PTS-STARTPTS[p{i}]")
        else:                                                # the photo's camera move, already rendered
            f.append(f"[{i}:v]fps={FPS},setsar=1,eq=contrast=1.06:saturation=1.12,tpad=stop_mode=clone:stop_duration=1,trim=duration={durs[i]:.2f},setpts=PTS-STARTPTS[p{i}]")
        f.append(f"[{n + i}:v]format=rgba,setpts=PTS-STARTPTS[s{i}]")
        f.append(f"[{2 * n + i}:v]format=rgba,tpad=stop_mode=clone:stop_duration={durs[i]:.2f},trim=duration={durs[i]:.2f},setpts=PTS-STARTPTS[a{i}]")
        f.append(f"[p{i}][s{i}]overlay=0:0:shortest=1[q{i}];[q{i}][a{i}]overlay=0:{caps[i][3]}:eof_action=repeat,format=yuv420p[b{i}]")
    e = 3 * n
    ed = durs[-1]
    try:
        from PIL import Image as _I
        _w, _h = _I.open(end_img).size; full_card = _h / _w > 1.6          # a full 9:16 branded card (see-through) vs a 4:5 slide
    except Exception:
        full_card = False
    f.append(f"[{e + 1}:v]scale={W}:{HH}:force_original_aspect_ratio=increase,crop={W}:{HH},setsar=1,boxblur=28:2,eq=brightness=-0.15[eb];"
             f"[{e}:v]{'scale=%d:%d' % (W, HH) if full_card else 'scale=%d:-2' % (W - 80)},setsar=1,format=rgba[ef];[eb][ef]overlay=x=(W-w)/2:y=(H-h)/2,zoompan=z='1.0+0.03*on/{int(ed*FPS)}':d=1:s={W}x{HH}:fps={FPS},trim=duration={ed:.2f},setpts=PTS-STARTPTS,format=yuv420p[b{n}]")
    last, t_acc = "b0", durs[0]; t0 = rng.randrange(len(TRANS))
    for i in range(1, n + 1):
        tr = TRANS[(t0 + i) % len(TRANS)] if i < n else "fade"
        off = t_acc - T * i
        f.append(f"[{last}][b{i}]xfade=transition={tr}:duration={T}:offset={off:.2f}[x{i}]")
        last = f"x{i}"; t_acc += durs[i]
    total = sum(durs) - T * n
    cmd += ["-filter_complex", ";".join(f), "-map", f"[{last}]"]
    if music:
        a = 3 * n + 2
        cmd += ["-map", f"{a}:a", "-af", f"afade=t=in:d=0.4,afade=t=out:st={total - 0.8:.2f}:d=0.8", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-t", f"{total:.2f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    if DEFER is not None:
        DEFER.append((cmd, out))
    else:
        subprocess.run(cmd, check=True, timeout=600)
    make_hook_reel.credit = credit if music else None
    return out, bool(music)
