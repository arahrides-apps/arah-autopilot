"""Finds number plates in car photos and fades them out (open-source YOLOv9 plate detector from
github.com/ankandrew/open-image-models, MIT licence, run with onnxruntime: no key, no limits).

Used on car photos from the web (stock photos often show foreign plates). Your own Drive photos are left as they are.
"""
import io, logging, pathlib, urllib.request
log = logging.getLogger("plates")

MODEL_URL = "https://github.com/ankandrew/open-image-models/releases/download/assets/yolo-v9-s-608-license-plates-end2end.onnx"
MODEL = pathlib.Path(__file__).resolve().parent.parent / "cache" / "models" / "plates-yolo-v9-s-608.onnx"
SIZE = 608
_S = [None, False]          # session, tried
STATS = {"photos": 0, "plates": 0}


def _session():
    if _S[1]:
        return _S[0]
    _S[1] = True
    try:
        import onnxruntime as ort
        if not MODEL.exists() or MODEL.stat().st_size < 1_000_000:
            MODEL.parent.mkdir(parents=True, exist_ok=True)
            tmp = MODEL.with_suffix(".part")
            urllib.request.urlretrieve(MODEL_URL, tmp)
            tmp.rename(MODEL)
        so = ort.SessionOptions(); so.log_severity_level = 3
        _S[0] = ort.InferenceSession(str(MODEL), so, providers=["CPUExecutionProvider"])
    except Exception as e:
        log.warning("plate detector not available: %s", e)
    return _S[0]


def find(img, thresh=0.3):
    """PIL image -> list of (x1, y1, x2, y2, score) plate boxes in image pixels."""
    import numpy as np, cv2
    s = _session()
    if s is None:
        return []
    a = np.asarray(img.convert("RGB"))
    h, w = a.shape[:2]
    r = min(SIZE / h, SIZE / w)
    nw, nh = int(round(w * r)), int(round(h * r))
    dw, dh = (SIZE - nw) / 2, (SIZE - nh) / 2
    im = cv2.resize(a, (nw, nh), interpolation=cv2.INTER_LINEAR) if (nw, nh) != (w, h) else a
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    im = cv2.copyMakeBorder(im, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114))
    x = (im.transpose(2, 0, 1)[None].astype(np.float32) / 255.0)
    out = s.run(None, {s.get_inputs()[0].name: x})[0]
    boxes = []
    for row in out.reshape(-1, out.shape[-1]):
        score = float(row[6])
        if score < thresh:
            continue
        x1, y1, x2, y2 = (row[1] - dw) / r, (row[2] - dh) / r, (row[3] - dw) / r, (row[4] - dh) / r
        boxes.append((max(0, int(x1)), max(0, int(y1)), min(w, int(x2)), min(h, int(y2)), score))
    return boxes


def fade(img, boxes=None):
    """Blur each plate hard and soften the edges, so it reads as 'no plate' without a black box. -> (image, n)"""
    from PIL import Image, ImageFilter, ImageDraw
    boxes = find(img) if boxes is None else boxes
    STATS["photos"] += 1
    if not boxes:
        return img, 0
    img = img.convert("RGB")
    for x1, y1, x2, y2, _ in boxes:
        bw, bh = x2 - x1, y2 - y1
        px, py = int(bw * 0.18) + 4, int(bh * 0.35) + 4               # a little margin round the plate
        X1, Y1, X2, Y2 = max(0, x1 - px), max(0, y1 - py), min(img.width, x2 + px), min(img.height, y2 + py)
        region = img.crop((X1, Y1, X2, Y2))
        small = region.resize((max(1, region.width // 12), max(1, region.height // 12)), Image.BILINEAR)
        blurred = small.resize(region.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(4, bh // 3)))
        mask = Image.new("L", region.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((px // 2, py // 2, region.width - px // 2, region.height - py // 2),
                                               radius=max(4, bh // 3), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(max(3, min(px, py) // 2)))
        img.paste(blurred, (X1, Y1), mask)
    STATS["plates"] += len(boxes)
    return img, len(boxes)
