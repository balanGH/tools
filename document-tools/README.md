# 📄 Document Tools

Offline PDF utilities. Files never leave your machine.

```bash
pip install -r requirements.txt     # pypdf + pillow + pymupdf (pymupdf only for pdf2images)
```

## `pdf_tools.py`

Run with no arguments for an interactive menu:

```bash
python pdf_tools.py
```

Or use a sub-command:

| Task | Command |
|------|---------|
| Merge PDFs (in given order) | `python pdf_tools.py merge a.pdf b.pdf c.pdf -o merged.pdf` |
| Merge only some pages of each | `python pdf_tools.py merge a.pdf b.pdf -o out.pdf --pages "1-3" all` |
| Reorder pages | `python pdf_tools.py reorder in.pdf "3,1,2,4-end"` |
| Reverse page order | `python pdf_tools.py reverse in.pdf` |
| Extract pages | `python pdf_tools.py extract in.pdf "2,5-7"` |
| Delete pages | `python pdf_tools.py delete in.pdf "1,10-12"` |
| Rotate pages | `python pdf_tools.py rotate in.pdf 90 --pages "1-3"` |
| Split: one file per page | `python pdf_tools.py split in.pdf` |
| Split: every N pages | `python pdf_tools.py split in.pdf --every 5` |
| Split: by ranges | `python pdf_tools.py split in.pdf --ranges 1-3 4-end` |
| Images → PDF | `python pdf_tools.py images2pdf scan1.jpg scan2.png -o scans.pdf --page-size a4` |
| Compress (default level: medium) | `python pdf_tools.py compress in.pdf --level high` |
| Compress to a target size | `python pdf_tools.py compress in.pdf --max-kb 500` |
| PDF → images | `python pdf_tools.py pdf2images in.pdf --dpi 200 -f jpg --pages 1-3` |
| Info (pages, sizes, metadata) | `python pdf_tools.py info in.pdf` |

Without `-o`, output is written next to the input as `name_reordered.pdf`, `name_extract.pdf` and so on.

### Page specs

Pages are numbered from 1.

| Spec | Meaning |
|------|---------|
| `1,3,5` | pages 1, 3 and 5 |
| `4-8` | pages 4 to 8 |
| `4-end` | page 4 to the last page |
| `-1` | the last page (`-2` is second to last) |
| `10-1` | pages 10 down to 1 (reversed) |
| `all` | every page |

For `reorder`, any page you leave out of the spec is dropped (the tool warns you). Repeating a page duplicates it.

Encrypted PDFs prompt for the password.

### Compression

`compress` re-encodes embedded images as JPEG at a lower quality and caps their longest side. It also compresses page streams, merges duplicate objects and strips metadata. Text stays selectable and searchable.

| Level | Image quality | Longest side | Use for |
|-------|---------------|--------------|---------|
| `low` | 85 | 3000 px | light reduction, near original |
| `medium` | 70 | 2000 px | email and sharing (default) |
| `high` | 50 | 1400 px | small files, still readable |
| `extreme` | 35 | 1000 px | smallest size, visible loss |

- `--max-kb N` tries each level in turn until the file fits, and keeps the smallest if none does.
- `--quality`, `--max-dim` and `--grayscale` fine-tune a level.
- Images with transparency masks are left untouched.
- If the result isn't smaller, the original is copied unchanged.

Scanned PDFs shrink the most. PDFs that are mostly text or vector graphics shrink very little.

### PDF → images

Pages are saved as `name_images/name_page01.png` by default. DPI guide: 72 for screen, 150 by default, 300 for print. Use `-f jpg -q 85` for smaller files.
