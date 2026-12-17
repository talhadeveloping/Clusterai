![ClutterAI](assets/banner.png)

# 🧹 ClutterAI — Your Personal Digital Organizer

Local-first, privacy-safe Python app that scans a cluttered folder (Downloads, Desktop, …),
finds duplicates and similar photos, suggests categories and names, and safely organizes files
with **one-click undo**. Nothing is ever deleted and nothing moves until you confirm.

> 📸 *Screenshots: add `docs/preview.png`, `docs/storage.png`, `docs/undo.png` here.*

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Python 3.10+ required. The browser opens at http://localhost:8501.

## How to use

1. **Sidebar:** paste the folder path (defaults to your Downloads) and tweak settings.
2. **Scan folder** → review the **Preview** table (category, duplicate status, proposed path, suggested name, size).
   Untick *Include* on any file you want to leave alone, or skip whole categories.
3. **Dry run** is ON by default: *Organize My Files* only lists what *would* happen.
   Turn it off, tick the confirmation box, and click **Organize My Files** to move files.
4. **History & Undo** tab → **One-Click Undo** moves everything back (or pick a specific transaction).
5. **Storage Analyzer** tab → space used per category (bar chart + metrics).

## What it does

| Feature | How |
|---|---|
| Smart sorting | Extension + filename rules → PDFs, Images, Screenshots, Documents, Archives, Installers, Videos, Others |
| Duplicates | SHA-256; oldest copy stays as "original", the rest go to `Duplicates/` (never deleted) |
| Similar photos | Perceptual hash (`imagehash`; built-in dHash fallback) within the same category, Hamming distance ≤ slider value. Highest-resolution image is kept as "best" |
| Screenshot cleaner | Filename keywords, or PNG at a common screen resolution |
| Document recognition | Resume/CV, Invoice, Certificate from filename, then a text peek (pypdf / python-docx / openpyxl) → subfolders like `PDFs/Resumes` |
| Smart renaming | `IMG_20261208_1234.jpg → Image_2026-12-08_1234.jpg`, `Screenshot 2026-12-08 at 10.11.12.png → Screenshot_2026-12-08_10-11-12.png`, whitespace/odd-character cleanup, doc-type prefix |
| Old files | Not used (newer of last-accessed / last-modified) in N days (default 180) → `Old_Files/<type>/` |
| Project detection | ≥3 files sharing a leading name token (e.g. `website_*`) → suggestion; optionally moved to `Projects/<name>/` |
| Undo | SQLite log with transaction ID + timestamp + old/new path for every move |

Files land in `<your folder>/Organized_ClutterAI/<Category>/…`. The undo log lives in
`Organized_ClutterAI/.clutterai_log.sqlite`.

## Safety

- Dry run by default; explicit confirmation required to move anything.
- Never deletes. Name collisions get `_1`, `_2`, …
- Every source/destination must stay inside the folder you chose.
- Skips hidden/system files, Office lock files, in-progress downloads (`.crdownload`, `.part`, …), symlinks, the output folder and unreadable items (reported, not fatal).
- Sub-folders are **not** scanned by default (so project folders stay intact); enable *Include sub-folders* if you want that.
- The app restores each file's last-accessed time after reading it, so scanning doesn't make old files look new.

## Optional AI hook (off by default)

Without any key the app runs entirely on rule-based logic. To enable AI renaming / document
recognition, set a key **before** launching, then tick *Use AI…* in the sidebar:

```bash
export GROQ_API_KEY=...          # free tier; or GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY
export CLUTTERAI_PROVIDER=groq   # optional: groq | gemini | openai | anthropic
export CLUTTERAI_MODEL=...       # optional model override
```

Only the file **name** and a short text snippet (≤1500 chars) are sent. Any API error silently
falls back to the rules. To plug in another model, edit `call_llm()` in `ai_helper.py`.

## Testing

```bash
python test_organizer.py                       # end-to-end: scan → dry run → organize → undo
python test_organizer.py --make-demo ~/demo    # create a messy sample folder, then point the UI at it
```

## Files

```
app.py              Streamlit UI
organizer.py        scanning, hashing, categorization, duplicates, planning, moving, undo
ai_helper.py        optional AI hooks + rule-based fallbacks
test_organizer.py   unit/end-to-end tests + demo-folder generator
requirements.txt
README.md
```

## Notes

- Streamlit has no native folder picker, so the folder is entered as a path.
- HEIC images are categorized as Images but can't be perceptually hashed without extra plugins.
- On systems that don't track access time (noatime mounts), "last used" falls back to modified time.
