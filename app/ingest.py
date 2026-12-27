"""Ephemeral ingestion: bytes go to poppler/tesseract over pipes; no scan is written to disk."""
import csv, io, os, resource, subprocess, threading
import numpy as np
from PIL import Image, ImageOps
from . import config, parsers, xmlimport

_ocr_lock = threading.Semaphore(config.OCR_JOBS)      # bounded: each job may use up to 1 GB
Image.MAX_IMAGE_PIXELS = 40_000_000

class UploadError(Exception):
    pass

def sniff(data) -> str:
    head = bytes(data[:8])
    if head.startswith(b"%PDF-"): return "pdf"
    if head.startswith(b"\xff\xd8\xff"): return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"): return "png"
    raise UploadError("Only genuine PDF, JPEG or PNG files are accepted")

def _limits():
    """A hostile file cannot use unlimited memory or CPU in the parser processes."""
    resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
    resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))

def _run(cmd, data):
    try:
        p = subprocess.run(cmd, input=bytes(data), capture_output=True, timeout=90, preexec_fn=_limits,
                           env={"PATH": os.environ.get("PATH", ""), "OMP_THREAD_LIMIT": "1"})   # no app secrets
    except subprocess.TimeoutExpired:
        raise UploadError("The file took too long to read")
    if p.returncode != 0:
        if b"Incorrect password" in p.stderr:
            raise UploadError("This PDF is locked with a password. Upload an unlocked copy")
        raise UploadError("The file is damaged or could not be read")
    return p.stdout

def _pages(data, kind):
    if kind != "pdf":
        try:
            with Image.open(io.BytesIO(bytes(data))) as im:
                im.load()
        except Exception:
            raise UploadError("The image is damaged or too large")
        yield data
        return
    for n in range(1, config.MAX_PDF_PAGES + 1):
        try:
            png = _run(["pdftoppm", "-png", "-scale-to", "3500", "-f", str(n), "-l", str(n), "-singlefile", "-"], data)
        except UploadError:
            if n == 1: raise
            return
        if not png: return
        yield png

def deskew(img) -> bytes:
    """Straighten a tilted page in memory: pick the angle whose text rows have the sharpest profile."""
    with Image.open(io.BytesIO(bytes(img))) as src:
        g = ImageOps.exif_transpose(src).convert("L")
    small = g.copy(); small.thumbnail((700, 700))
    a = np.asarray(small, float)
    ink = Image.fromarray(((a < a.mean() - 1.5 * a.std()) * 255).astype("uint8"))
    score = lambda deg: float(np.var(np.asarray(ink.rotate(deg), float).sum(axis=1)))
    best = max((x / 2 for x in range(-16, 17)), key=score)
    if abs(best) >= 1:
        g = g.rotate(best, expand=True, fillcolor=int(np.median(a)), resample=Image.BICUBIC)
    out = io.BytesIO(); g.save(out, "PNG")
    return out.getvalue()

def ocr(data):
    """Returns (text, mean word confidence 0-100)."""
    kind = sniff(data)
    lines, confs = {}, []
    with _ocr_lock:
        for page, img in enumerate(_pages(data, kind)):
            img = deskew(img)
            tsv = _run(["tesseract", "stdin", "stdout", "-l", config.OCR_LANG, "--psm", "4", "tsv"], img).decode("utf-8", "replace")
            for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
                word, conf = (row.get("text") or "").strip(), float(row.get("conf") or -1)
                if word and conf >= 0:
                    lines.setdefault((page, row["block_num"], row["par_num"], row["line_num"]), []).append(word)
                    confs.append(conf)
    return "\n".join(" ".join(w) for w in lines.values()), (sum(confs) / len(confs) if confs else 0.0)

def process(buf: bytearray, declared_type: str | None):
    try:
        if len(buf) > config.MAX_UPLOAD: raise UploadError("File is larger than 10 MB")
        if xmlimport.looks_like_xml(buf):
            try: doc_type, fields = xmlimport.parse(buf, declared_type)
            except xmlimport.XMLError as e: raise UploadError(str(e))
            if doc_type not in parsers.DOC_TYPES: raise UploadError("Unknown document type")
            return doc_type, fields, 100.0, not fields["full_name"]
        text, conf = ocr(buf)
        doc_type = declared_type or parsers.classify(text)
        if doc_type not in parsers.DOC_TYPES:
            raise UploadError("Could not identify the document. Choose its type and try again")
        fields = parsers.parse(text, doc_type)
        detected = parsers.classify(text)
        if detected and detected != doc_type:
            fields["warnings"].append(f"Looks like a {detected} document, but {doc_type} was selected")
        review = conf < config.MIN_OCR_CONFIDENCE or not fields["full_name"] or bool(
            [w for w in fields["warnings"] if "MRZ" in w or "disagree" in w])
        return doc_type, fields, round(conf, 1), review
    finally:
        buf[:] = bytes(len(buf))       # best effort: Python may hold other copies until freed
