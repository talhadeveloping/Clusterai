"""
organizer.py - Core engine of ClutterAI (no Streamlit imports; fully unit-testable).

Pipeline:  scan_folder -> analyze_records -> build_plan -> execute_plan -> undo_transaction

Safety guarantees
-----------------
* Nothing is ever deleted. Duplicates are MOVED to <root>/Organized_ClutterAI/Duplicates.
* Every path touched must stay inside the user-chosen root folder.
* Symlinks, hidden/system files and inaccessible items are skipped without crashing.
* Every move is written to a SQLite log (transaction id + timestamp + old/new path).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import io
import shutil
import sqlite3
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import ai_helper

try:  # Pillow is needed for image dimensions / perceptual hashes
    from PIL import Image
    PIL_OK = True
except ImportError:  # pragma: no cover
    Image = None
    PIL_OK = False

try:  # imagehash is preferred; a built-in dHash is used as a fallback
    import imagehash
    IMAGEHASH_OK = True
except ImportError:
    imagehash = None
    IMAGEHASH_OK = False

logger = logging.getLogger("clutterai")

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
OUTPUT_DIR_NAME = "Organized_ClutterAI"
LOG_DB_NAME = ".clutterai_log.sqlite"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif", ".heic"}
DOC_EXTS = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".tar", ".gz"}
INSTALLER_EXTS = {".exe", ".msi", ".dmg", ".apk"}
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi"}
TEMP_EXTS = {".crdownload", ".part", ".partial", ".tmp", ".download"}  # in-progress downloads
SYSTEM_FILES = {"desktop.ini", "thumbs.db", ".ds_store", "ntuser.dat", "icon\r"}

CATEGORY_FOLDERS = {
    "PDFs": "PDFs", "Images": "Images", "Screenshots": "Screenshots", "Documents": "Documents",
    "Archives": "Archives", "Installers": "Installers", "Videos": "Videos",
    "Duplicates": "Duplicates", "Similar_Images": "Similar_Images",
    "Old_Files": "Old_Files", "Others": "Others",
}
DOC_FOLDERS = {"Resume": "Resumes", "Invoice": "Invoices", "Certificate": "Certificates"}

# Common screen resolutions (desktop + phone). Used with PNG-only to flag screenshots.
SCREEN_SIZES = {
    (1280, 720), (1280, 800), (1366, 768), (1440, 900), (1536, 864), (1600, 900), (1680, 1050),
    (1920, 1080), (1920, 1200), (2560, 1440), (2560, 1600), (2880, 1800), (2880, 1864),
    (3024, 1964), (3456, 2234), (3840, 2160),
    (750, 1334), (1080, 1920), (1080, 2340), (1080, 2400), (1125, 2436), (1170, 2532),
    (1179, 2556), (1284, 2778), (1290, 2796),
}
# Leading words that are too generic to indicate a "project"
PROJECT_STOPWORDS = {
    "img", "image", "images", "photo", "pic", "screenshot", "screen", "scan", "document", "doc",
    "file", "new", "copy", "untitled", "download", "vid", "video", "pxl", "dsc", "whatsapp",
    "final", "draft", "report", "invoice", "resume", "cv", "certificate", "the", "my", "a",
}


# ----------------------------------------------------------------------------
# Data classes
# ----------------------------------------------------------------------------
@dataclass
class Options:
    similar_threshold: int = 6      # max Hamming distance between perceptual hashes
    old_days: int = 180             # "not accessed in N days" => Old_Files
    group_projects: bool = False    # route project-like groups to Projects/<name>
    smart_rename: bool = True
    use_ai: bool = False            # only has effect if an API key is configured
    recursive: bool = False         # scan sub-folders too
    topic_sort: bool = False        # group PDFs/Documents into topic folders by CONTENT (rules, or AI when enabled)
    ai_max_calls: int = 40          # cap on AI requests per scan (protects free-tier quotas)
    now: Optional[float] = None     # injectable clock for tests


@dataclass
class FileRecord:
    path: str
    name: str
    ext: str
    size: int
    created: float
    modified: float
    accessed: float
    sha256: str = ""
    width: Optional[int] = None
    height: Optional[int] = None
    phash: Optional[str] = None
    base_category: str = "Others"
    category: str = "Others"
    doc_type: Optional[str] = None
    topic: Optional[str] = None
    project: Optional[str] = None
    is_old: bool = False
    dup_status: str = "Unique"
    related_to: Optional[str] = None   # path of the original this file duplicates / resembles
    suggested_name: str = ""
    dest_folder: str = ""              # relative to <root>/Organized_ClutterAI
    note: str = ""                     # non-fatal problems (e.g. could not hash)

    @property
    def last_used(self) -> float:
        # atime is unreliable on some systems (noatime mounts), so take the newest of atime/mtime
        return max(self.accessed, self.modified)


@dataclass
class ScanResult:
    root: str
    records: List[FileRecord] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


@dataclass
class PlannedMove:
    src: str
    dest: str
    category: str


@dataclass
class TransactionResult:
    txn_id: str
    dry_run: bool
    moved: List[Tuple[str, str]] = field(default_factory=list)
    failed: List[Tuple[str, str]] = field(default_factory=list)


@dataclass
class UndoResult:
    txn_id: Optional[str]
    restored: int = 0
    failed: List[Tuple[str, str]] = field(default_factory=list)


ProgressFn = Optional[Callable[[int, int, str], None]]


# ----------------------------------------------------------------------------
# Small utilities
# ----------------------------------------------------------------------------
def human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024 or unit == "TB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} TB"


def is_within(root: Path, path: Path) -> bool:
    """True if `path` is inside `root` (works for paths that do not exist yet)."""
    try:
        r = os.path.normcase(os.path.abspath(root))
        p = os.path.normcase(os.path.abspath(path))
        return os.path.commonpath([r, p]) == r
    except ValueError:
        return False


def unique_path(path: Path, reserved: Optional[set] = None) -> Path:
    """Return a non-colliding path by appending _1, _2, ... before the extension."""
    reserved = reserved if reserved is not None else set()
    candidate, n = path, 0
    while candidate.exists() or os.path.normcase(str(candidate)) in reserved:
        n += 1
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
    reserved.add(os.path.normcase(str(candidate)))
    return candidate


def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def _is_skippable(name: str, st: os.stat_result) -> bool:
    low = name.lower()
    if low.startswith(".") or low.startswith("~$") or low in SYSTEM_FILES:
        return True
    if os.path.splitext(low)[1] in TEMP_EXTS:
        return True
    attrs = getattr(st, "st_file_attributes", 0)  # Windows hidden (0x2) / system (0x4)
    return bool(attrs & 0x2 or attrs & 0x4)


# ----------------------------------------------------------------------------
# 1) Scanning
# ----------------------------------------------------------------------------
def scan_folder(root: str, recursive: bool = False, progress: ProgressFn = None) -> ScanResult:
    """Collect FileRecords (stat info only). Skips hidden/system files, symlinks, the output folder."""
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        raise NotADirectoryError(f"Not a folder: {root_path}")
    result = ScanResult(root=str(root_path))

    def on_error(err: OSError) -> None:
        result.errors.append(f"Cannot access {err.filename}: {err.strerror or err}")

    for dirpath, dirnames, filenames in os.walk(root_path, onerror=on_error, followlinks=False):
        if recursive:
            dirnames[:] = [d for d in dirnames
                           if not d.startswith(".") and d != OUTPUT_DIR_NAME
                           and not os.path.islink(os.path.join(dirpath, d))]
        else:
            dirnames[:] = []
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            try:
                if os.path.islink(full):
                    continue
                st = os.stat(full)
                if not os.path.isfile(full) or _is_skippable(fn, st):
                    continue
                result.records.append(FileRecord(
                    path=full, name=fn, ext=os.path.splitext(fn)[1].lower(), size=st.st_size,
                    created=getattr(st, "st_birthtime", st.st_ctime),
                    modified=st.st_mtime, accessed=st.st_atime))
            except OSError as exc:
                result.errors.append(f"Skipped {full}: {exc}")
        if progress:
            progress(len(result.records), 0, f"Scanning {dirpath}")
    result.records.sort(key=lambda r: r.path.lower())
    return result


# ----------------------------------------------------------------------------
# 2) Per-file analysis helpers
# ----------------------------------------------------------------------------
def _dhash(img) -> str:
    """Fallback 64-bit difference hash (used only when `imagehash` is not installed)."""
    small = img.convert("L").resize((9, 8), Image.LANCZOS)
    px = list(small.tobytes())  # 'L' mode => 1 byte per pixel
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (1 if px[row * 9 + col] > px[row * 9 + col + 1] else 0)
    return f"{bits:016x}"


def image_info(path: str) -> Tuple[Optional[int], Optional[int], Optional[str]]:
    """Return (width, height, perceptual_hash_hex). Any failure -> Nones."""
    if not PIL_OK:
        return None, None, None
    try:
        with Image.open(path) as img:
            width, height = img.size
            try:
                img.draft("RGB", (256, 256))  # fast JPEG decode at reduced size
            except Exception:
                pass
            ph = str(imagehash.phash(img)) if IMAGEHASH_OK else _dhash(img)
            return width, height, ph
    except Exception as exc:  # corrupt/unsupported image, decompression bomb, etc.
        logger.info("Image analysis failed for %s: %s", path, exc)
        return None, None, None


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def is_screenshot(rec: FileRecord) -> bool:
    low = rec.name.lower()
    if "screenshot" in low or "screen shot" in low or "screen_shot" in low or "screen-shot" in low:
        return True
    if rec.ext == ".png" and rec.width and rec.height:  # PNG + exact screen size => likely screenshot
        return (rec.width, rec.height) in SCREEN_SIZES or (rec.height, rec.width) in SCREEN_SIZES
    return False


def classify_by_type(rec: FileRecord) -> str:
    if rec.ext == ".pdf":
        return "PDFs"
    if rec.ext in IMAGE_EXTS:
        return "Screenshots" if is_screenshot(rec) else "Images"
    if rec.ext in DOC_EXTS:
        return "Documents"
    if rec.ext in ARCHIVE_EXTS:
        return "Archives"
    if rec.ext in INSTALLER_EXTS:
        return "Installers"
    if rec.ext in VIDEO_EXTS:
        return "Videos"
    return "Others"


def peek_text(path: str, limit: int = 1500) -> str:
    """Best-effort text snippet from pdf/docx/xlsx/txt for document recognition. Never raises."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if os.path.getsize(path) > 50 * 1024 * 1024:
            return ""
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(path)
            return (reader.pages[0].extract_text() or "")[:limit] if reader.pages else ""
        if ext == ".docx":
            import docx
            return " ".join(p.text for p in docx.Document(path).paragraphs[:25])[:limit]
        if ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            cells = []
            for row in wb.worksheets[0].iter_rows(max_row=10, values_only=True):
                cells.extend(str(c) for c in row if c is not None)
            wb.close()
            return " ".join(cells)[:limit]
        if ext == ".txt":
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                return fh.read(limit)
    except Exception as exc:
        logger.info("peek_text failed for %s: %s", path, exc)
    return ""


def _restore_times(rec: FileRecord) -> None:
    """Reading a file can refresh its 'last accessed' time; put it back so Old_Files stays accurate."""
    try:
        os.utime(rec.path, (rec.accessed, rec.modified))
    except OSError:
        pass


# ----------------------------------------------------------------------------
# 3) Cross-file detection (duplicates, similar images, projects)
# ----------------------------------------------------------------------------
def detect_duplicates(records: List[FileRecord]) -> int:
    """Exact duplicates via SHA-256. Oldest-modified copy is the 'original'; others -> Duplicates."""
    groups: Dict[str, List[FileRecord]] = {}
    for r in records:
        if r.sha256 and r.size > 0:
            groups.setdefault(r.sha256, []).append(r)
    count = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda r: (r.modified, len(r.name), r.path))
        original = group[0]
        original.dup_status = f"Original ({len(group) - 1} duplicate{'s' if len(group) > 2 else ''})"
        for dup in group[1:]:
            dup.category = "Duplicates"
            dup.dup_status = f"Duplicate of {original.name}"
            dup.related_to = original.path
            count += 1
    return count


def detect_similar_images(records: List[FileRecord], threshold: int) -> int:
    """Group visually similar images (perceptual-hash distance <= threshold)."""
    cands = [r for r in records if r.phash and r.category != "Duplicates"]
    parent = list(range(len(cands)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(cands)):
        for j in range(i + 1, len(cands)):
            if cands[i].base_category == cands[j].base_category and \
                    hamming(cands[i].phash, cands[j].phash) <= threshold:
                parent[find(i)] = find(j)

    clusters: Dict[int, List[FileRecord]] = {}
    for idx, rec in enumerate(cands):
        clusters.setdefault(find(idx), []).append(rec)

    count = 0
    for group in clusters.values():
        if len(group) < 2:
            continue
        # keep the highest-resolution (then largest) image as the "best" one
        group.sort(key=lambda r: ((r.width or 0) * (r.height or 0), r.size), reverse=True)
        best = group[0]
        best.dup_status = f"Best of {len(group)} similar images"
        for other in group[1:]:
            other.category = "Similar_Images"
            other.dup_status = f"Similar to {best.name}"
            other.related_to = best.path
            count += 1
    return count


def detect_projects(records: List[FileRecord], min_files: int = 3) -> Dict[str, int]:
    """Group files that share a leading name token (e.g. 'website_logo', 'website_notes', ...)."""
    buckets: Dict[str, List[FileRecord]] = {}
    for r in records:
        if r.category in ("Duplicates", "Similar_Images"):
            continue
        tokens = [t for t in re.split(r"[_\-\s.]+", os.path.splitext(r.name)[0]) if t]
        if not tokens:
            continue
        key = tokens[0].lower()
        if len(key) < 3 or key.isdigit() or key in PROJECT_STOPWORDS:
            continue
        buckets.setdefault(key, []).append(r)
    found: Dict[str, int] = {}
    for key, group in buckets.items():
        if len(group) >= min_files:
            label = re.split(r"[_\-\s.]+", group[0].name)[0]
            for r in group:
                r.project = label
            found[label] = len(group)
    return found


# ----------------------------------------------------------------------------
# 4) Destination folders + full analysis
# ----------------------------------------------------------------------------
def destination_folder(rec: FileRecord, opts: Options) -> str:
    """Folder (relative to the output dir) for a record."""
    if rec.category in ("Duplicates", "Similar_Images"):
        return CATEGORY_FOLDERS[rec.category]
    base = CATEGORY_FOLDERS[rec.base_category]
    if rec.is_old:
        return f"{CATEGORY_FOLDERS['Old_Files']}/{base}"
    if opts.group_projects and rec.project:
        return f"Projects/{ai_helper.safe_stem(rec.project)}"
    if rec.doc_type in DOC_FOLDERS:
        return f"{base}/{DOC_FOLDERS[rec.doc_type]}"
    if rec.topic:
        return f"{base}/{rec.topic}"
    return base


def analyze_records(records: List[FileRecord], opts: Options, progress: ProgressFn = None) -> List[FileRecord]:
    """Fill in hashes, categories, duplicate/similar/old/project/doc-type info, names and folders."""
    now = opts.now or datetime.now().timestamp()
    total = len(records)
    ai_helper.set_call_budget(opts.ai_max_calls if opts.use_ai else None)   # one cap for ALL AI calls this scan

    # Per-file facts
    for i, rec in enumerate(records, 1):
        try:
            rec.sha256 = sha256_file(rec.path)
        except OSError as exc:  # locked / permission denied
            rec.note = f"Could not read: {exc}"
            logger.warning("Hash failed for %s: %s", rec.path, exc)
        if rec.ext in IMAGE_EXTS:
            rec.width, rec.height, rec.phash = image_info(rec.path)
        rec.base_category = rec.category = classify_by_type(rec)
        _restore_times(rec)
        if progress:
            progress(i, total, f"Analyzing {rec.name}")

    # Cross-file facts
    detect_duplicates(records)
    detect_similar_images(records, opts.similar_threshold)

    for rec in records:
        # Old files (not used in N days) - only if not already duplicate/similar
        if rec.category not in ("Duplicates", "Similar_Images"):
            rec.is_old = (now - rec.last_used) > opts.old_days * 86400
            if rec.is_old:
                rec.category = "Old_Files"

    # Document recognition: filename first (cheap); read file text only when name is inconclusive
    snippets: Dict[str, str] = {}
    for rec in records:
        if rec.base_category in ("PDFs", "Documents") and rec.category not in ("Duplicates", "Similar_Images"):
            doc = ai_helper.rule_based_doc_type(rec.name)
            if not doc:
                snippets[rec.path] = peek_text(rec.path)
                _restore_times(rec)
                doc = ai_helper.recognize_document(rec.name, snippets[rec.path], use_ai=opts.use_ai)
            rec.doc_type = doc

    # Content-based topics: read the document text and group by what it is ABOUT (rules, or AI when enabled)
    if opts.topic_sort:
        for rec in records:
            if rec.base_category in ("PDFs", "Documents") and not rec.doc_type \
                    and rec.category not in ("Duplicates", "Similar_Images"):
                if rec.path not in snippets:
                    snippets[rec.path] = peek_text(rec.path)
                    _restore_times(rec)
                rec.topic = ai_helper.suggest_topic(rec.name, snippets[rec.path], use_ai=opts.use_ai)
            if progress:
                progress(0, 0, f"Reading {rec.name}")

    detect_projects(records)

    for rec in records:
        # Never rename duplicates/similar copies: keep their original names for easy comparison
        if opts.smart_rename and rec.category not in ("Duplicates", "Similar_Images"):
            rec.suggested_name = ai_helper.smart_rename(
                rec.name, rec.doc_type, snippets.get(rec.path, ""), use_ai=opts.use_ai)
        else:
            rec.suggested_name = rec.name
        rec.dest_folder = destination_folder(rec, opts)
    ai_helper.set_call_budget(None)
    return records


def analyze_folder(root: str, opts: Optional[Options] = None, progress: ProgressFn = None) -> ScanResult:
    """Convenience: scan + analyze."""
    opts = opts or Options()
    result = scan_folder(root, recursive=opts.recursive, progress=progress)
    analyze_records(result.records, opts, progress)
    return result


def storage_by_category(records: List[FileRecord]) -> Dict[str, Dict[str, int]]:
    """{category: {'files': n, 'bytes': total}} for the Storage Analyzer."""
    out: Dict[str, Dict[str, int]] = {}
    for r in records:
        slot = out.setdefault(r.category, {"files": 0, "bytes": 0})
        slot["files"] += 1
        slot["bytes"] += r.size
    return out


# ----------------------------------------------------------------------------
# 5) Plan + execute
# ----------------------------------------------------------------------------
def build_plan(records: List[FileRecord], root: str) -> List[PlannedMove]:
    """Turn records into concrete moves with collision-free destinations (_1, _2, ...)."""
    root_path = Path(root).resolve()
    out_dir = root_path / OUTPUT_DIR_NAME
    reserved: set = set()
    plan: List[PlannedMove] = []
    for rec in records:
        src = Path(rec.path)
        if not is_within(root_path, src):
            continue  # safety: never touch anything outside the chosen root
        dest = unique_path(out_dir / rec.dest_folder / (rec.suggested_name or rec.name), reserved)
        if os.path.normcase(str(dest)) == os.path.normcase(str(src)):
            continue
        plan.append(PlannedMove(str(src), str(dest), rec.category))
    return plan


def _open_db(root: Path) -> sqlite3.Connection:
    out = root / OUTPUT_DIR_NAME
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(out / LOG_DB_NAME)
    conn.execute("""CREATE TABLE IF NOT EXISTS transactions(
        txn_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, root TEXT NOT NULL,
        file_count INTEGER DEFAULT 0, status TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS moves(
        id INTEGER PRIMARY KEY AUTOINCREMENT, txn_id TEXT NOT NULL, timestamp TEXT NOT NULL,
        old_path TEXT NOT NULL, new_path TEXT NOT NULL, status TEXT NOT NULL)""")
    return conn


def execute_plan(plan: List[PlannedMove], root: str, dry_run: bool = True,
                 progress: ProgressFn = None) -> TransactionResult:
    """Move files according to `plan` and log them. dry_run=True (default) moves NOTHING."""
    root_path = Path(root).resolve()
    txn_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    result = TransactionResult(txn_id=txn_id, dry_run=dry_run)
    if dry_run:
        result.moved = [(m.src, m.dest) for m in plan]
        return result

    conn = _open_db(root_path)
    try:
        conn.execute("INSERT INTO transactions VALUES (?,?,?,?,?)",
                     (txn_id, datetime.now().isoformat(timespec="seconds"), str(root_path), 0, "applied"))
        conn.commit()
        for i, move in enumerate(plan, 1):
            try:
                src, dest = Path(move.src), Path(move.dest)
                if not (is_within(root_path, src) and is_within(root_path, dest)):
                    raise PermissionError("path outside chosen root folder")
                if src.is_symlink() or not src.is_file():
                    raise FileNotFoundError("source is missing or not a regular file")
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    dest = unique_path(dest)
                shutil.move(str(src), str(dest))
                conn.execute("INSERT INTO moves(txn_id,timestamp,old_path,new_path,status) VALUES (?,?,?,?,?)",
                             (txn_id, datetime.now().isoformat(timespec="seconds"), str(src), str(dest), "moved"))
                conn.commit()  # commit per move so a crash never loses undo info
                result.moved.append((str(src), str(dest)))
            except Exception as exc:
                logger.error("Move failed %s -> %s: %s", move.src, move.dest, exc)
                result.failed.append((move.src, str(exc)))
            if progress:
                progress(i, len(plan), f"Moving {os.path.basename(move.src)}")
        conn.execute("UPDATE transactions SET file_count=? WHERE txn_id=?", (len(result.moved), txn_id))
        conn.commit()
    finally:
        conn.close()
    return result


# ----------------------------------------------------------------------------
# 6) History + Undo
# ----------------------------------------------------------------------------
def list_transactions(root: str) -> List[dict]:
    """Newest first. Returns [] when the folder has never been organized."""
    db = Path(root).expanduser().resolve() / OUTPUT_DIR_NAME / LOG_DB_NAME
    if not db.exists():
        return []
    conn = sqlite3.connect(db)
    try:
        rows = conn.execute("SELECT txn_id,timestamp,file_count,status FROM transactions "
                            "ORDER BY timestamp DESC, rowid DESC").fetchall()
    finally:
        conn.close()
    return [{"txn_id": r[0], "timestamp": r[1], "file_count": r[2], "status": r[3]} for r in rows]


def _remove_empty_dirs(out_dir: Path) -> None:
    for dirpath, _dirs, _files in os.walk(out_dir, topdown=False):
        if Path(dirpath) != out_dir:
            try:
                os.rmdir(dirpath)  # only succeeds when empty - never deletes content
            except OSError:
                pass


def undo_transaction(root: str, txn_id: Optional[str] = None) -> UndoResult:
    """Move files of a transaction back to their original paths (latest 'applied' one by default)."""
    root_path = Path(root).expanduser().resolve()
    db = root_path / OUTPUT_DIR_NAME / LOG_DB_NAME
    if not db.exists():
        return UndoResult(txn_id=None)
    conn = sqlite3.connect(db)
    try:
        if txn_id is None:
            row = conn.execute("SELECT txn_id FROM transactions WHERE status='applied' "
                               "ORDER BY timestamp DESC, rowid DESC LIMIT 1").fetchone()
            if not row:
                return UndoResult(txn_id=None)
            txn_id = row[0]
        result = UndoResult(txn_id=txn_id)
        moves = conn.execute("SELECT id,old_path,new_path FROM moves WHERE txn_id=? AND status='moved' "
                             "ORDER BY id DESC", (txn_id,)).fetchall()
        for move_id, old_path, new_path in moves:
            try:
                cur, target = Path(new_path), Path(old_path)
                if not (is_within(root_path, cur) and is_within(root_path, target)):
                    raise PermissionError("path outside chosen root folder")
                if not cur.is_file():
                    conn.execute("UPDATE moves SET status='missing' WHERE id=?", (move_id,))
                    raise FileNotFoundError("file no longer at organized location")
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():  # original spot was reused meanwhile -> don't overwrite
                    target = unique_path(target)
                shutil.move(str(cur), str(target))
                conn.execute("UPDATE moves SET status='undone' WHERE id=?", (move_id,))
                result.restored += 1
            except Exception as exc:
                logger.error("Undo failed for %s: %s", new_path, exc)
                result.failed.append((new_path, str(exc)))
            conn.commit()
        conn.execute("UPDATE transactions SET status=? WHERE txn_id=?",
                     ("undone" if not result.failed else "partially_undone", txn_id))
        conn.commit()
    finally:
        conn.close()
    _remove_empty_dirs(root_path / OUTPUT_DIR_NAME)
    return result


def zip_folder_bytes(folder: Path) -> bytes:
    """Zip a folder (skipping the SQLite undo log) into memory - used for the online download button."""
    folder = Path(folder)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(folder.rglob("*")):
            if p.is_file() and p.name != LOG_DB_NAME:
                zf.write(p, p.relative_to(folder).as_posix())
    return buf.getvalue()
