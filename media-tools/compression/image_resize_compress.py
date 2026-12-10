"""
Offline image resizer / compressor.

  * compress to a target file size   (--max-kb 100, optionally --min-kb 20)
  * resize to exact dimensions       (--size 1280x720, --size 35x45mm --dpi 300)
  * keep aspect ratio with one side  (--width 800  or  --height 600)
  * presets for common uses          (--preset passport | form-photo | signature ...)
  * convert format                   (--format jpg | png | webp)
  * batch: pass files and/or folders

Requires:  pip install pillow

Examples:
    python image_resize_compress.py photo.jpg --max-kb 200
    python image_resize_compress.py photo.jpg --size 600x600 --fit cover --max-kb 50
    python image_resize_compress.py sign.png --preset signature
    python image_resize_compress.py ./photos --width 1920 --format webp -d ./out
    python image_resize_compress.py                    (interactive mode)

Fit modes when --size is given:
    contain  keep aspect ratio, fit inside the box (result may be smaller)  [default]
    cover    keep aspect ratio, fill the box and crop the overflow (exact size)
    pad      keep aspect ratio, fit inside and pad with --bg colour (exact size)
    stretch  ignore aspect ratio (exact size)
"""

import argparse
import io
import os
import sys

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("Pillow is required:  pip install pillow")

CYAN, YELLOW, GREEN, RED, BLUE, RESET = (
    "\033[96m", "\033[93m", "\033[92m", "\033[91m", "\033[94m", "\033[0m")

if os.name == "nt":
    os.system("")  # enable ANSI colours in the Windows console

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif")

# Typical requirements. Exam / government forms differ: check yours and
# override with --size / --min-kb / --max-kb when needed.
PRESETS = {
    "passport":   dict(size="35x45mm", dpi=300, fit="cover", fmt="jpg", max_kb=250),
    "form-photo": dict(size="200x230", fit="cover", fmt="jpg", min_kb=20, max_kb=50),
    "signature":  dict(size="140x60", fit="pad", fmt="jpg", min_kb=10, max_kb=20),
    "a4-scan":    dict(size="2480x3508", fit="contain", fmt="jpg", max_kb=1024),
    "square-dp":  dict(size="1080x1080", fit="cover", fmt="jpg", max_kb=500),
    "hd":         dict(size="1920x1080", fit="contain", fmt="jpg"),
    "thumbnail":  dict(size="320x320", fit="contain", fmt="jpg", max_kb=50),
}

FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}


# ---------------------------------------------------------------- sizing

def parse_size(text, dpi=300):
    """'1280x720' -> (1280, 720);  '35x45mm' at 300 dpi -> (413, 531)."""
    t = text.lower().replace(" ", "")
    unit = None
    for u in ("mm", "cm", "in"):
        if t.endswith(u):
            unit, t = u, t[: -len(u)]
    w, h = (float(v) for v in t.split("x"))
    if unit:
        per_inch = {"mm": 25.4, "cm": 2.54, "in": 1.0}[unit]
        w, h = w / per_inch * dpi, h / per_inch * dpi
    if w <= 0 or h <= 0:
        raise ValueError(f"bad size: {text}")
    return round(w), round(h)


def resize(im, size=None, width=None, height=None, fit="contain", bg="white",
           upscale=False):
    if size:
        tw, th = size
        if fit == "stretch":
            return im.resize((tw, th), Image.LANCZOS)
        if fit == "cover":
            return ImageOps.fit(im, (tw, th), Image.LANCZOS)
        if fit == "pad":
            return ImageOps.pad(im, (tw, th), Image.LANCZOS, color=bg)
        # contain
        if not upscale and im.width <= tw and im.height <= th:
            return im
        return ImageOps.contain(im, (tw, th), Image.LANCZOS)
    if width or height:
        ratio = min(width / im.width if width else float("inf"),
                    height / im.height if height else float("inf"))
        if ratio >= 1 and not upscale:
            return im
        return im.resize((max(1, round(im.width * ratio)),
                          max(1, round(im.height * ratio))), Image.LANCZOS)
    return im


# ---------------------------------------------------------------- encoding

def prepare_mode(im, fmt, bg="white"):
    """JPEG has no alpha: flatten transparent images onto bg."""
    if fmt == "JPEG":
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            flat = Image.new("RGB", im.size, bg)
            flat.paste(im, mask=im.split()[-1])
            return flat
        return im.convert("RGB") if im.mode != "RGB" else im
    if fmt == "WEBP" and im.mode not in ("RGB", "RGBA"):
        return im.convert("RGBA" if "A" in im.mode or im.mode == "P" else "RGB")
    return im


def encode(im, fmt, quality=None, dpi=None):
    buf = io.BytesIO()
    kw = {}
    if dpi:
        kw["dpi"] = (dpi, dpi)
    if fmt == "JPEG":
        q = quality or 85
        kw.update(quality=q, optimize=True, progressive=True,
                  subsampling="4:2:0" if q < 90 else "4:4:4")
    elif fmt == "WEBP":
        kw.update(quality=quality or 85, method=6)
    elif fmt == "PNG":
        kw.update(optimize=True)
        if quality is not None and quality < 100:
            # "quality" for PNG = palette size; fewer colours -> smaller file
            colors = max(2, int(256 * quality / 100))
            src = im if im.mode in ("RGB", "RGBA") else im.convert("RGBA")
            im = src.quantize(colors=colors, method=Image.FASTOCTREE if src.mode == "RGBA"
                              else Image.MEDIANCUT, dither=Image.FLOYDSTEINBERG)
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def fit_to_size(im, fmt, max_kb, min_kb=None, dpi=None, lock_size=False):
    """Find the best quality (and, if needed, smaller dimensions) under max_kb.

    Returns (bytes, image_used, quality).
    """
    limit = max_kb * 1024
    lo_q = 5 if fmt != "PNG" else 2

    def best_quality(img):
        # binary search highest quality whose output fits
        lo, hi, best = lo_q, 100 if fmt == "PNG" else 95, None
        while lo <= hi:
            mid = (lo + hi) // 2
            data = encode(img, fmt, mid, dpi)
            if len(data) <= limit:
                best = (data, mid)
                lo = mid + 1
            else:
                hi = mid - 1
        return best

    # lossless PNG may already fit
    if fmt == "PNG":
        data = encode(im, fmt, None, dpi)
        if len(data) <= limit:
            return data, im, 100

    current = im
    while True:
        found = best_quality(current)
        if found:
            data, q = found
            if min_kb and len(data) < min_kb * 1024:
                print(f"    {YELLOW}note: best result is {len(data) / 1024:.1f} KB, below "
                      f"--min-kb {min_kb} even at max quality{RESET}")
            return data, current, q
        if lock_size:
            data = encode(current, fmt, lo_q, dpi)
            print(f"    {YELLOW}warning: cannot reach {max_kb} KB at {current.width}x"
                  f"{current.height}; smallest is {len(data) / 1024:.1f} KB. "
                  f"Use --allow-shrink to reduce dimensions.{RESET}")
            return data, current, lo_q
        # shrink dimensions and try again
        smallest = encode(current, fmt, lo_q, dpi)
        factor = max(0.5, min(0.9, (limit / len(smallest)) ** 0.5))
        nw, nh = int(current.width * factor), int(current.height * factor)
        if nw < 16 or nh < 16:
            return smallest, current, lo_q
        current = im.resize((nw, nh), Image.LANCZOS)


# ---------------------------------------------------------------- pipeline

def process(path, out_path, opts):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)  # apply camera rotation; EXIF is not copied
    orig_kb = os.path.getsize(path) / 1024
    orig_dims = im.size

    fmt_key = (opts.format or os.path.splitext(path)[1][1:]).lower()
    fmt = FORMATS.get(fmt_key, "JPEG")
    im = resize(im, opts.size, opts.width, opts.height, opts.fit, opts.bg, opts.upscale)
    im = prepare_mode(im, fmt, opts.bg)

    exact = bool(opts.size) and opts.fit in ("cover", "pad", "stretch")
    if opts.max_kb:
        data, im, q = fit_to_size(im, fmt, opts.max_kb, opts.min_kb, opts.dpi,
                                  lock_size=exact and not opts.allow_shrink)
    else:
        q = opts.quality
        data = encode(im, fmt, q, opts.dpi)
        if opts.min_kb and len(data) < opts.min_kb * 1024:
            print(f"    {YELLOW}note: {len(data) / 1024:.1f} KB is below --min-kb {opts.min_kb}{RESET}")

    # re-encoding an already small file can make it bigger: keep the original
    same_fmt = FORMATS.get(os.path.splitext(path)[1][1:].lower()) == fmt
    if (same_fmt and im.size == orig_dims and len(data) > orig_kb * 1024
            and not opts.dpi and not (opts.min_kb and orig_kb < opts.min_kb)):
        with open(path, "rb") as fh:
            data = fh.read()
        q = "original"

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(data)

    new_kb = len(data) / 1024
    change = (1 - new_kb / orig_kb) * 100 if orig_kb else 0
    change_txt = f"{change:.0f}% smaller" if change >= 0 else f"{-change:.0f}% larger"
    print(f"{GREEN}  {os.path.basename(path)}{RESET}: {orig_dims[0]}x{orig_dims[1]} "
          f"{orig_kb:,.1f} KB  ->  {im.width}x{im.height} {new_kb:,.1f} KB "
          f"(q={q or 'default'}, {change_txt})  ->  {out_path}")


def collect(inputs):
    files = []
    for item in inputs:
        if os.path.isdir(item):
            for name in sorted(os.listdir(item)):
                if name.lower().endswith(IMAGE_EXTS):
                    files.append(os.path.join(item, name))
        elif os.path.isfile(item):
            files.append(item)
        else:
            print(f"{RED}not found: {item}{RESET}")
    return files


def output_path(src, opts, many):
    base, ext = os.path.splitext(os.path.basename(src))
    ext = "." + (opts.format if opts.format and opts.format != "jpeg" else
                 ("jpg" if opts.format == "jpeg" else ext[1:].lower()))
    if ext.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    if opts.out and not many:
        return opts.out
    folder = opts.out_dir or os.path.dirname(os.path.abspath(src))
    suffix = "" if opts.out_dir else opts.suffix
    return os.path.join(folder, f"{base}{suffix}{ext}")


def apply_preset(opts):
    if not opts.preset:
        return
    p = PRESETS[opts.preset]
    opts.dpi = opts.dpi or p.get("dpi")
    opts.size = opts.size or p.get("size")
    opts.fit = opts.fit or p.get("fit")
    opts.format = opts.format or p.get("fmt")
    opts.max_kb = opts.max_kb or p.get("max_kb")
    opts.min_kb = opts.min_kb or p.get("min_kb")


def run(opts):
    apply_preset(opts)
    opts.fit = opts.fit or "contain"
    if isinstance(opts.size, str):
        opts.size = parse_size(opts.size, opts.dpi or 300)
    if opts.format:
        opts.format = opts.format.lower()
        if opts.format not in FORMATS:
            raise ValueError(f"unsupported format {opts.format}")
    if opts.min_kb and opts.max_kb and opts.min_kb > opts.max_kb:
        raise ValueError("--min-kb is larger than --max-kb")

    files = collect(opts.inputs)
    if not files:
        raise ValueError("no images found")
    many = len(files) > 1
    print(f"{CYAN}Processing {len(files)} image(s)...{RESET}")
    for f in files:
        out = output_path(f, opts, many)
        if os.path.abspath(out) == os.path.abspath(f) and not opts.overwrite:
            out = os.path.splitext(out)[0] + "_out" + os.path.splitext(out)[1]
        try:
            process(f, out, opts)
        except Exception as e:  # keep going in batch mode
            print(f"{RED}  {f}: {e}{RESET}")


# ---------------------------------------------------------------- interactive

def interactive():
    def ask(prompt, default=None):
        hint = f" [{default}]" if default else ""
        v = input(f"{BLUE}{prompt}{hint}:{RESET} ").strip().strip("'\"")
        return v or default

    print(f"{CYAN}=== Offline Image Resize / Compress ==={RESET}")
    opts = build_parser().parse_args([])
    opts.inputs = [ask("Image file or folder")]

    print(f"  {YELLOW}Presets:{RESET} " + ", ".join(PRESETS) + "  (enter to skip)")
    opts.preset = ask("Preset", "") or None
    if opts.preset and opts.preset not in PRESETS:
        raise ValueError("unknown preset")
    if not opts.preset:
        dims = ask("Size WxH (e.g. 1280x720, 35x45mm), or W for width only", "")
        if dims:
            if "x" in dims.lower():
                opts.size = dims
                if dims.lower().endswith(("mm", "cm", "in")):
                    opts.dpi = int(ask("DPI", "300"))
                opts.fit = ask("Fit: contain / cover / pad / stretch", "contain")
            else:
                opts.width = int(dims)
        kb = ask("Max file size in KB (enter to skip)", "")
        opts.max_kb = float(kb) if kb else None
        if opts.max_kb:
            kb = ask("Min file size in KB (enter to skip)", "")
            opts.min_kb = float(kb) if kb else None
        else:
            q = ask("Quality 1-100 (enter = default)", "")
            opts.quality = int(q) if q else None
        opts.format = ask("Output format: jpg / png / webp (enter = same)", "") or None
    if os.path.isdir(opts.inputs[0]):
        opts.out_dir = ask("Output folder", os.path.join(opts.inputs[0], "resized"))
    run(opts)


def build_parser():
    p = argparse.ArgumentParser(
        description="Offline image resize & compress (target KB, exact size, presets)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="presets: " + ", ".join(
            f"{k} ({v['size']}{', <=' + str(v['max_kb']) + 'KB' if v.get('max_kb') else ''})"
            for k, v in PRESETS.items()))
    p.add_argument("inputs", nargs="*", help="image files and/or folders")
    p.add_argument("-o", "--out", help="output file (single input only)")
    p.add_argument("-d", "--out-dir", help="output folder (batch)")
    p.add_argument("--suffix", default="_resized", help="added to file names when no --out/-d")
    p.add_argument("--overwrite", action="store_true", help="allow writing over the input file")

    p.add_argument("--preset", choices=PRESETS)
    p.add_argument("--size", help="WxH in px, or with mm/cm/in, e.g. 35x45mm")
    p.add_argument("--width", type=int, help="target width, keeps aspect ratio")
    p.add_argument("--height", type=int, help="target height, keeps aspect ratio")
    p.add_argument("--fit", choices=["contain", "cover", "pad", "stretch"])
    p.add_argument("--bg", default="white", help="pad / transparency colour (default white)")
    p.add_argument("--dpi", type=int, help="DPI for mm/cm/in sizes and stored in file")
    p.add_argument("--upscale", action="store_true", help="allow enlarging small images")

    p.add_argument("--max-kb", type=float, help="maximum output size in KB")
    p.add_argument("--min-kb", type=float, help="warn if output is below this size")
    p.add_argument("--allow-shrink", action="store_true",
                   help="with exact --size, allow smaller dimensions to reach --max-kb")
    p.add_argument("-q", "--quality", type=int,
                   help="quality when no --max-kb (default 85 for jpg/webp, lossless png)")
    p.add_argument("-f", "--format", help="jpg, png or webp (default: same as input)")
    return p


def main():
    try:
        if len(sys.argv) == 1:
            interactive()
        else:
            run(build_parser().parse_args())
    except ValueError as e:
        sys.exit(f"{RED}Error: {e}{RESET}")
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
