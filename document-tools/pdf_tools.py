"""
Offline PDF toolkit: merge, reorder, extract, delete, rotate, split,
compress, PDF -> images, images -> PDF and info. Nothing is uploaded anywhere.

Requires:  pip install pypdf pillow pymupdf
           (pillow: compress / images2pdf,  pymupdf: pdf2images only)

Run with no arguments for an interactive menu, or use sub-commands:
    python pdf_tools.py merge a.pdf b.pdf c.pdf -o merged.pdf
    python pdf_tools.py merge a.pdf b.pdf -o out.pdf --pages "1-3" "all"
    python pdf_tools.py reorder in.pdf "3,1,2,4-end" -o out.pdf
    python pdf_tools.py reverse in.pdf -o out.pdf
    python pdf_tools.py extract in.pdf "2,5-7" -o out.pdf
    python pdf_tools.py delete in.pdf "1,10-12" -o out.pdf
    python pdf_tools.py rotate in.pdf 90 --pages "1-3" -o out.pdf
    python pdf_tools.py split in.pdf --every 1          (one file per page)
    python pdf_tools.py split in.pdf --ranges "1-3" "4-end"
    python pdf_tools.py images2pdf scan1.jpg scan2.png -o scans.pdf
    python pdf_tools.py compress in.pdf --level medium
    python pdf_tools.py compress in.pdf --max-kb 500
    python pdf_tools.py pdf2images in.pdf --dpi 200 --format jpg --pages "1-3"
    python pdf_tools.py info in.pdf

Page specs are 1-based:  "1,3,5-8"   "4-end"   "end"   "10-1" (reverse range)
"""

import argparse
import io
import os
import sys

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:
    sys.exit("pypdf is required:  pip install pypdf")

CYAN, YELLOW, GREEN, RED, BLUE, RESET = (
    "\033[96m", "\033[93m", "\033[92m", "\033[91m", "\033[94m", "\033[0m")

if os.name == "nt":
    os.system("")  # enable ANSI colours in the Windows console


# ---------------------------------------------------------------- helpers

def parse_pages(spec, total):
    """Turn a spec like '1,3,5-8,10-end' into a list of 0-based page indexes.

    Order and duplicates are kept, so the spec doubles as a reorder list.
    """
    if spec is None or spec.strip().lower() in ("", "all"):
        return list(range(total))

    def num(token):
        token = token.strip().lower()
        if token in ("end", "last", "$"):
            return total
        n = int(token)
        if n < 0:              # -1 = last page, -2 = second to last ...
            n = total + 1 + n
        if not 1 <= n <= total:
            raise ValueError(f"page {token} out of range (1-{total})")
        return n

    pages = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        # a range has a '-' that is not a leading minus sign
        dash = part.find("-", 1)
        if dash > 0:
            start, end = num(part[:dash]), num(part[dash + 1:])
            step = 1 if end >= start else -1
            pages.extend(range(start - 1, end - 1 + step, step))
        else:
            pages.append(num(part) - 1)
    if not pages:
        raise ValueError("no pages selected")
    return pages


def open_pdf(path, password=None):
    reader = PdfReader(path)
    if reader.is_encrypted:
        if password is None:
            password = input(f"{YELLOW}{path} is encrypted. Password:{RESET} ")
        if not reader.decrypt(password):
            raise ValueError(f"wrong password for {path}")
    return reader


def write_pages(reader_pages, out_path):
    """reader_pages: iterable of pypdf PageObject."""
    writer = PdfWriter()
    for page in reader_pages:
        writer.add_page(page)
    write(writer, out_path)


def write(writer, out_path):
    folder = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(folder, exist_ok=True)
    writer.compress_identical_objects()
    with open(out_path, "wb") as fh:
        writer.write(fh)
    size_kb = os.path.getsize(out_path) / 1024
    print(f"{GREEN}Saved {out_path}  ({len(writer.pages)} pages, {size_kb:,.0f} KB){RESET}")


def default_out(path, suffix):
    base, _ = os.path.splitext(path)
    return f"{base}_{suffix}.pdf"


# ---------------------------------------------------------------- commands

def cmd_merge(files, out, page_specs=None):
    if len(files) < 2:
        raise ValueError("give at least two PDFs to merge")
    if page_specs and len(page_specs) != len(files):
        raise ValueError("--pages needs one spec per input file (use 'all' for whole file)")
    writer = PdfWriter()
    for i, path in enumerate(files):
        reader = open_pdf(path)
        spec = page_specs[i] if page_specs else None
        idx = parse_pages(spec, len(reader.pages))
        for p in idx:
            writer.add_page(reader.pages[p])
        print(f"  + {path}: {len(idx)} page(s)")
    write(writer, out)


def cmd_reorder(path, spec, out):
    reader = open_pdf(path)
    idx = parse_pages(spec, len(reader.pages))
    missing = sorted(set(range(len(reader.pages))) - set(idx))
    if missing:
        print(f"{YELLOW}Note: pages {', '.join(str(m + 1) for m in missing)} "
              f"are not in the new order and will be dropped.{RESET}")
    write_pages((reader.pages[i] for i in idx), out)


def cmd_reverse(path, out):
    reader = open_pdf(path)
    write_pages(reversed(list(reader.pages)), out)


def cmd_extract(path, spec, out):
    reader = open_pdf(path)
    idx = parse_pages(spec, len(reader.pages))
    write_pages((reader.pages[i] for i in idx), out)


def cmd_delete(path, spec, out):
    reader = open_pdf(path)
    drop = set(parse_pages(spec, len(reader.pages)))
    keep = [i for i in range(len(reader.pages)) if i not in drop]
    if not keep:
        raise ValueError("that would delete every page")
    write_pages((reader.pages[i] for i in keep), out)


def cmd_rotate(path, angle, spec, out):
    if angle % 90:
        raise ValueError("angle must be a multiple of 90")
    reader = open_pdf(path)
    targets = set(parse_pages(spec, len(reader.pages)))
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        added = writer.add_page(page)
        if i in targets:
            added.rotate(angle)
    write(writer, out)


def cmd_split(path, every=None, ranges=None, out_dir=None):
    reader = open_pdf(path)
    total = len(reader.pages)
    base = os.path.splitext(os.path.basename(path))[0]
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(path)), f"{base}_split")

    if ranges:
        groups = [parse_pages(r, total) for r in ranges]
    else:
        every = every or 1
        groups = [list(range(s, min(s + every, total))) for s in range(0, total, every)]

    width = len(str(len(groups)))
    for n, idx in enumerate(groups, 1):
        first, last = idx[0] + 1, idx[-1] + 1
        label = f"p{first}" if first == last else f"p{first}-{last}"
        out = os.path.join(out_dir, f"{base}_{str(n).zfill(width)}_{label}.pdf")
        write_pages((reader.pages[i] for i in idx), out)


def cmd_images2pdf(images, out, page_size=None):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise SystemExit("Pillow is required for images2pdf:  pip install pillow")

    # page sizes in points at 72 dpi; images are fitted inside with a margin
    sizes = {"a4": (595, 842), "letter": (612, 792)}
    frames = []
    for path in images:
        im = ImageOps.exif_transpose(Image.open(path))
        if im.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", im.size, "white")
            im = im.convert("RGBA")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        if page_size:
            pw, ph = sizes[page_size]
            if im.width > im.height:          # landscape image -> landscape page
                pw, ph = ph, pw
            scale = 150 / 72                  # render page at 150 dpi
            pw, ph = int(pw * scale), int(ph * scale)
            margin = int(36 * scale)
            fitted = ImageOps.contain(im, (pw - 2 * margin, ph - 2 * margin))
            page = Image.new("RGB", (pw, ph), "white")
            page.paste(fitted, ((pw - fitted.width) // 2, (ph - fitted.height) // 2))
            im = page
        frames.append(im)
        print(f"  + {path}")
    if not frames:
        raise ValueError("no images given")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    frames[0].save(out, "PDF", save_all=True, append_images=frames[1:],
                   resolution=150 if page_size else 72)
    print(f"{GREEN}Saved {out}  ({len(frames)} pages, "
          f"{os.path.getsize(out) / 1024:,.0f} KB){RESET}")


# compression levels: JPEG quality for embedded images, longest side in px
LEVELS = {
    "low":     dict(quality=85, max_dim=3000),   # light, near-original look
    "medium":  dict(quality=70, max_dim=2000),   # good for sharing / email
    "high":    dict(quality=50, max_dim=1400),   # small, still readable
    "extreme": dict(quality=35, max_dim=1000),   # smallest, visible loss
}


def _compress_bytes(path, quality, max_dim, grayscale=False, strip_meta=True):
    """Compress a PDF in memory. Returns (bytes, images_recompressed)."""
    from PIL import Image

    reader = open_pdf(path)
    writer = PdfWriter(clone_from=reader)
    seen, changed = set(), 0

    for page in writer.pages:
        for img in page.images:
            ref = img.indirect_reference
            if ref is None or ref.idnum in seen:
                continue
            seen.add(ref.idnum)
            obj = ref.get_object()
            # skip masks / transparency (replacing would drop them) and 1-bit art
            if (obj.get("/SMask") is not None or obj.get("/Mask") is not None
                    or obj.get("/ImageMask") or obj.get("/BitsPerComponent", 8) == 1):
                continue
            try:
                old_len = len(obj._data)          # size as stored in the file
                pil = img.image
                if pil.mode not in ("RGB", "L"):
                    pil = pil.convert("RGB")
                if grayscale and pil.mode != "L":
                    pil = pil.convert("L")
                if max(pil.size) > max_dim:
                    pil.thumbnail((max_dim, max_dim), Image.LANCZOS)
                trial = io.BytesIO()
                pil.save(trial, "JPEG", quality=quality, optimize=True)
                if trial.tell() < old_len * 0.9:      # only if clearly smaller
                    img.replace(pil, quality=quality)
                    changed += 1
            except Exception:
                continue    # unusual colour spaces etc.: leave the image as is

    for page in writer.pages:
        page.compress_content_streams()
    writer.compress_identical_objects()   # merge duplicates, drop orphans
    if strip_meta:
        writer.metadata = None

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue(), changed


def cmd_compress(path, out, level="medium", max_kb=None, quality=None, max_dim=None,
                 grayscale=False):
    try:
        import PIL  # noqa: F401
    except ImportError:
        raise SystemExit("Pillow is required for compress:  pip install pillow")

    orig = os.path.getsize(path)
    if max_kb:
        # try progressively stronger levels until the target is met
        order = list(LEVELS)
        best = None
        for name in order[order.index(level):] if level else order:
            data, changed = _compress_bytes(path, grayscale=grayscale, **LEVELS[name])
            print(f"  level {name:<8}: {len(data) / 1024:,.0f} KB")
            if best is None or len(data) < len(best[0]):
                best = (data, changed, name)
            if len(data) <= max_kb * 1024:
                break
        data, changed, level = best
        if len(data) > max_kb * 1024:
            print(f"{YELLOW}Could not reach {max_kb} KB; smallest is "
                  f"{len(data) / 1024:,.0f} KB. Text, fonts and vector drawings are not "
                  f"reduced; for scans try --grayscale or a lower --quality / --max-dim.{RESET}")
    else:
        params = dict(LEVELS[level])
        if quality:
            params["quality"] = quality
        if max_dim:
            params["max_dim"] = max_dim
        data, changed = _compress_bytes(path, grayscale=grayscale, **params)

    if len(data) >= orig:
        print(f"{YELLOW}Already well compressed: result was not smaller, "
              f"copying the original.{RESET}")
        with open(path, "rb") as fh:
            data = fh.read()
        changed = 0

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as fh:
        fh.write(data)
    saved = (1 - len(data) / orig) * 100
    print(f"{GREEN}Saved {out}: {orig / 1024:,.0f} KB -> {len(data) / 1024:,.0f} KB "
          f"({saved:.1f}% smaller, {changed} image(s) recompressed, level {level}){RESET}")


def cmd_pdf2images(path, spec=None, dpi=150, fmt="png", quality=90, out_dir=None,
                   password=None):
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError:
            raise SystemExit("PyMuPDF is required for pdf2images:  pip install pymupdf")

    doc = pymupdf.open(path)
    if doc.needs_pass:
        if not doc.authenticate(password or input(f"{YELLOW}Password:{RESET} ")):
            raise ValueError("wrong password")
    base = os.path.splitext(os.path.basename(path))[0]
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(path)), f"{base}_images")
    os.makedirs(out_dir, exist_ok=True)

    fmt = "jpg" if fmt == "jpeg" else fmt
    idx = parse_pages(spec, doc.page_count)
    width = len(str(doc.page_count))
    for i in idx:
        pix = doc[i].get_pixmap(dpi=dpi, alpha=False)
        out = os.path.join(out_dir, f"{base}_page{str(i + 1).zfill(width)}.{fmt}")
        if fmt == "jpg":
            pix.save(out, jpg_quality=quality)
        else:
            pix.save(out)
        print(f"  page {i + 1}: {pix.width}x{pix.height}  ->  {out}")
    doc.close()
    print(f"{GREEN}Saved {len(idx)} image(s) to {out_dir}{RESET}")


def cmd_info(path):
    reader = open_pdf(path)
    meta = reader.metadata or {}
    print(f"{CYAN}{path}{RESET}")
    print(f"  Pages     : {len(reader.pages)}")
    print(f"  Size      : {os.path.getsize(path) / 1024:,.0f} KB")
    print(f"  Encrypted : {reader.is_encrypted}")
    for key in ("/Title", "/Author", "/Creator", "/Producer"):
        if meta.get(key):
            print(f"  {key[1:]:<10}: {meta[key]}")
    for i, page in enumerate(reader.pages[:50], 1):
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        rot = page.get("/Rotate", 0)
        print(f"  page {i:>3}: {w / 72 * 25.4:.0f} x {h / 72 * 25.4:.0f} mm"
              + (f"  rotated {rot}" if rot else ""))
    if len(reader.pages) > 50:
        print(f"  ... {len(reader.pages) - 50} more")


# ---------------------------------------------------------------- interactive

def ask(prompt, default=None):
    hint = f" [{default}]" if default else ""
    val = input(f"{BLUE}{prompt}{hint}:{RESET} ").strip().strip("'\"")
    return val or default


def ask_files(prompt):
    print(f"{BLUE}{prompt} (one per line, empty line to finish){RESET}")
    files = []
    while True:
        line = input(f"  {len(files) + 1}> ").strip().strip("'\"")
        if not line:
            return files
        if os.path.isdir(line):
            found = sorted(os.path.join(line, f) for f in os.listdir(line))
            files.extend(found)
            print(f"    added {len(found)} files from folder")
        elif os.path.isfile(line):
            files.append(line)
        else:
            print(f"    {RED}not found{RESET}")


def interactive():
    menu = {
        "1": "Merge PDFs",
        "2": "Reorder pages",
        "3": "Reverse page order",
        "4": "Extract pages",
        "5": "Delete pages",
        "6": "Rotate pages",
        "7": "Split PDF",
        "8": "Images -> PDF",
        "9": "PDF info",
        "10": "Compress PDF",
        "11": "PDF -> images",
    }
    print(f"{CYAN}=== Offline PDF Tools ==={RESET}")
    for k, v in menu.items():
        print(f"  {YELLOW}{k}{RESET}. {v}")
    choice = ask("Choose")

    if choice == "1":
        files = [f for f in ask_files("PDF files in merge order") if f.lower().endswith(".pdf")]
        print("Order:")
        for i, f in enumerate(files, 1):
            print(f"  {i}. {os.path.basename(f)}")
        new = ask("New file order, e.g. 2,1,3 (enter to keep)")
        if new:
            files = [files[i] for i in parse_pages(new, len(files))]
        cmd_merge(files, ask("Output", "merged.pdf"))
    elif choice == "10":
        path = ask("PDF file")
        print(f"  {os.path.getsize(path) / 1024:,.0f} KB.  Levels: " + ", ".join(LEVELS))
        target = ask("Target size in KB (enter to pick a level instead)")
        if target:
            cmd_compress(path, ask("Output", default_out(path, "compressed")),
                         level="low", max_kb=float(target))
        else:
            cmd_compress(path, ask("Output", default_out(path, "compressed")),
                         level=ask("Level", "medium"))
    elif choice == "11":
        path = ask("PDF file")
        cmd_pdf2images(path, ask("Pages", "all"), int(ask("DPI (72 screen, 150, 300 print)", "150")),
                       ask("Format: png / jpg", "png"))
    elif choice in ("2", "3", "4", "5", "6", "7", "9"):
        path = ask("PDF file")
        total = len(open_pdf(path).pages)
        print(f"  {total} pages")
        if choice == "2":
            cmd_reorder(path, ask("New order, e.g. 3,1,2,4-end"), ask("Output", default_out(path, "reordered")))
        elif choice == "3":
            cmd_reverse(path, ask("Output", default_out(path, "reversed")))
        elif choice == "4":
            cmd_extract(path, ask("Pages to keep, e.g. 1,3-5"), ask("Output", default_out(path, "extract")))
        elif choice == "5":
            cmd_delete(path, ask("Pages to delete, e.g. 2,7-9"), ask("Output", default_out(path, "deleted")))
        elif choice == "6":
            angle = int(ask("Angle (90, 180, 270, -90)", "90"))
            cmd_rotate(path, angle, ask("Pages", "all"), ask("Output", default_out(path, "rotated")))
        elif choice == "7":
            mode = ask("Split (1) every N pages or (2) by ranges", "1")
            if mode == "2":
                ranges = ask("Ranges separated by ';', e.g. 1-3;4-8;9-end").split(";")
                cmd_split(path, ranges=ranges)
            else:
                cmd_split(path, every=int(ask("Pages per file", "1")))
        else:
            cmd_info(path)
    elif choice == "8":
        imgs = [f for f in ask_files("Images in page order")
                if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"))]
        size = ask("Page size: original / a4 / letter", "original")
        cmd_images2pdf(imgs, ask("Output", "images.pdf"), None if size == "original" else size)
    else:
        print(f"{RED}Unknown choice{RESET}")


# ---------------------------------------------------------------- CLI

def main():
    if len(sys.argv) == 1:
        try:
            interactive()
        except (ValueError, OSError) as e:
            print(f"{RED}Error: {e}{RESET}")
        except KeyboardInterrupt:
            print()
        return

    p = argparse.ArgumentParser(description="Offline PDF tools")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("merge", help="merge PDFs in the given order")
    s.add_argument("files", nargs="+")
    s.add_argument("-o", "--out", default="merged.pdf")
    s.add_argument("--pages", nargs="+", help="one page spec per input file, e.g. '1-3' all '2'")

    for name, hlp in (("reorder", "write pages in a new order"),
                      ("extract", "keep only these pages"),
                      ("delete", "remove these pages")):
        s = sub.add_parser(name, help=hlp)
        s.add_argument("file")
        s.add_argument("pages", help="page spec, e.g. '3,1,2,4-end'")
        s.add_argument("-o", "--out")

    s = sub.add_parser("reverse", help="reverse page order")
    s.add_argument("file")
    s.add_argument("-o", "--out")

    s = sub.add_parser("rotate", help="rotate pages clockwise")
    s.add_argument("file")
    s.add_argument("angle", type=int, help="90, 180, 270 or negative")
    s.add_argument("--pages", default="all")
    s.add_argument("-o", "--out")

    s = sub.add_parser("split", help="split into several PDFs")
    s.add_argument("file")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--every", type=int, help="pages per output file (default 1)")
    g.add_argument("--ranges", nargs="+", help="e.g. 1-3 4-8 9-end")
    s.add_argument("-d", "--out-dir")

    s = sub.add_parser("images2pdf", help="combine images into one PDF")
    s.add_argument("images", nargs="+")
    s.add_argument("-o", "--out", default="images.pdf")
    s.add_argument("--page-size", choices=["a4", "letter"], help="fit images on fixed-size pages")

    s = sub.add_parser("compress", help="shrink PDF by recompressing images and streams")
    s.add_argument("file")
    s.add_argument("-o", "--out")
    s.add_argument("--level", choices=LEVELS, default=None,
                   help="low / medium (default) / high / extreme")
    s.add_argument("--max-kb", type=float, help="try stronger levels until under this size")
    s.add_argument("--quality", type=int, help="override JPEG quality for images (1-95)")
    s.add_argument("--max-dim", type=int, help="override longest image side in px")
    s.add_argument("--grayscale", action="store_true", help="convert images to grayscale")

    s = sub.add_parser("pdf2images", help="render pages to PNG/JPG (needs pymupdf)")
    s.add_argument("file")
    s.add_argument("--pages", default="all")
    s.add_argument("--dpi", type=int, default=150, help="72 screen, 150 default, 300 print")
    s.add_argument("-f", "--format", choices=["png", "jpg", "jpeg"], default="png")
    s.add_argument("-q", "--quality", type=int, default=90, help="JPG quality")
    s.add_argument("-d", "--out-dir")

    s = sub.add_parser("info", help="show page count, sizes, metadata")
    s.add_argument("file")

    a = p.parse_args()
    try:
        if a.cmd == "merge":
            cmd_merge(a.files, a.out, a.pages)
        elif a.cmd == "reorder":
            cmd_reorder(a.file, a.pages, a.out or default_out(a.file, "reordered"))
        elif a.cmd == "extract":
            cmd_extract(a.file, a.pages, a.out or default_out(a.file, "extract"))
        elif a.cmd == "delete":
            cmd_delete(a.file, a.pages, a.out or default_out(a.file, "deleted"))
        elif a.cmd == "reverse":
            cmd_reverse(a.file, a.out or default_out(a.file, "reversed"))
        elif a.cmd == "rotate":
            cmd_rotate(a.file, a.angle, a.pages, a.out or default_out(a.file, "rotated"))
        elif a.cmd == "split":
            cmd_split(a.file, a.every, a.ranges, a.out_dir)
        elif a.cmd == "images2pdf":
            cmd_images2pdf(a.images, a.out, a.page_size)
        elif a.cmd == "compress":
            level = a.level or ("low" if a.max_kb else "medium")
            cmd_compress(a.file, a.out or default_out(a.file, "compressed"), level,
                         a.max_kb, a.quality, a.max_dim, a.grayscale)
        elif a.cmd == "pdf2images":
            cmd_pdf2images(a.file, a.pages, a.dpi, a.format, a.quality, a.out_dir)
        elif a.cmd == "info":
            cmd_info(a.file)
    except (ValueError, OSError) as e:
        sys.exit(f"{RED}Error: {e}{RESET}")


if __name__ == "__main__":
    main()
