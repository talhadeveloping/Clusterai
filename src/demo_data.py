"""demo_data.py - builds a small, cluttered sample folder (used by the online demo button and the tests)."""
from __future__ import annotations

import os
import time
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def make_demo_folder(root: Path) -> None:
    """Create a small cluttered folder covering every category."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "invoice_march.pdf").write_bytes(b"%PDF-1.4 invoice A")
    (root / "invoice_march (1).pdf").write_bytes(b"%PDF-1.4 invoice A")      # exact duplicate
    (root / "my_cv_final.pdf").write_bytes(b"%PDF-1.4 resume")
    (root / "notes.txt").write_text("hello")
    (root / "bank_statement_march.txt").write_text("Account statement: payment received, tax and bank charges")
    (root / "semester_notes.txt").write_text("Lecture notes for the university course: syllabus and exam topics")
    (root / "setup.exe").write_bytes(b"MZ" * 50)
    (root / "backup.zip").write_bytes(b"PK" * 50)
    (root / "clip.mp4").write_bytes(b"\x00" * 200)
    (root / "mystery.xyz").write_bytes(b"???")
    (root / ".hidden_file").write_text("skip me")
    for n in ("logo", "notes", "wireframe"):                                  # project group
        (root / f"website_{n}.txt").write_text(n)
    old = root / "ancient_report.docx"
    old.write_bytes(b"old doc")
    t = time.time() - 400 * 86400
    os.utime(old, (t, t))                                                    # not used for 400 days
    if Image:
        Image.effect_noise((400, 300), 80).convert("RGB").save(root / "IMG_20261208_1234.jpg")
        Image.new("RGB", (1920, 1080), (30, 90, 160)).save(root / "Screenshot 2026-12-08 at 10.11.12.png")
        base = Image.effect_noise((300, 300), 90).convert("RGB")
        base.save(root / "holiday.jpg")
        base.resize((150, 150)).save(root / "holiday_small.jpg")             # visually similar
