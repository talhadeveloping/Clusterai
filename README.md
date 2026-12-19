![ClutterAI](assets/banner.png)

# 🧹 ClutterAI — Your Personal Digital Organizer

Local-first, privacy-safe Python app that scans a cluttered folder (Downloads, Desktop, …), finds duplicates
and similar photos, suggests categories and names, and safely organizes files with **one-click undo**.
Nothing is ever deleted and nothing moves until you confirm.

## Project structure

```
ClutterAI/
├── src/
│   ├── app.py            Streamlit UI
│   ├── organizer.py      scan, hash, categorize, duplicates, plan, move, undo (no UI code)
│   ├── ai_helper.py      optional AI hooks + rule-based fallback + .env loader
│   ├── demo_data.py      builds a messy sample folder (online demo button + tests)
│   ├── folder_picker.py  native "Browse…" dialog
│   └── launcher.py       desktop entry point (native window)
├── packaging/            build.bat, build.sh, installer.iss, requirements-build.txt
├── assets/               banner.png, icon.png, icon_512.png, icon.ico, icon.icns
├── tests/                test_organizer.py
├── .github/workflows/    build.yml (Windows + macOS + Linux builds)
├── .env.example          copy to .env for optional AI (see below)
├── .streamlit/config.toml  optional theme colors
├── PROJECT_CONTEXT.md    idea, rules and roadmap (give this to AI coding tools first)
├── requirements.txt
├── LICENSE
└── README.md
```

## How to run

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run src/app.py
```

Python 3.10+. The browser opens at http://localhost:8501. Prefer a desktop window? `python src/launcher.py`
(needs `pip install pywebview`; otherwise it opens your browser).

**Two modes** (sidebar):
- **Upload files (works online):** drop files in, or click *Load sample messy files*, scan, organize, then download
  the organized ZIP. Safe for a public deployment, since each visitor gets a private temp folder.
- **Local folder (desktop):** organize a real folder on your computer (type the path or use *Browse…*).

## Optional AI (no terminal needed)

ClutterAI works fully without AI. For smarter file names and document recognition:

1. Copy `.env.example` to `.env` (same folder as the `.exe` for the packaged app, or the project root when running from source).
   On macOS, for the packaged `.app`, use `~/.clutterai/.env`.
2. Paste **one** API key, for example `GROQ_API_KEY=gsk_...` (Groq has a free tier). Leave the others blank.
3. Restart the app and tick **Use AI…** in the sidebar.

| Variable | Meaning |
|---|---|
| `CLUTTERAI_PROVIDER` | `groq`, `gemini`, `openai` or `anthropic` (auto-detected from whichever key is set) |
| `CLUTTERAI_MODEL` | Optional model override, for when a provider retires a default |
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Your key. Never commit `.env` (it is git-ignored) |

Privacy: only the file **name** and a short text snippet (≤ 1500 characters) are sent, never the file. Any API error silently
falls back to the built-in rules. Real environment variables always override `.env`.
Default models: `llama-3.1-8b-instant` (Groq), `gemini-3.5-flash-lite` (Gemini), `gpt-4o-mini` (OpenAI), `claude-haiku-5-5` (Anthropic).

## Features

| Feature | How |
|---|---|
| Smart sorting | Extension + filename rules → PDFs, Images, Screenshots, Documents, Archives, Installers, Videos, Others |
| Duplicates | SHA-256; oldest copy stays as the original, the rest go to `Duplicates/` |
| Similar photos | Perceptual hash (`imagehash`, with a built-in fallback), adjustable sensitivity |
| Screenshot cleaner | Filename keywords, or PNG at a common screen resolution |
| Document recognition | Resume/CV, Invoice, Certificate from filename, then a text peek → `PDFs/Resumes` etc. |
| **Content-based topics** | Reads the first page of PDFs/documents and files them by topic (`Documents/Finance`, `Education`, …). Keyword rules always work; with AI on, an LLM proposes the topic. One shared cap limits AI requests per scan |
| Smart renaming | `IMG_20261208_1234.jpg → Image_2026-12-08_1234.jpg`, optional AI names |
| Old files | Not used for N days (default 180) → `Old_Files/` |
| Project detection | ≥3 files sharing a leading name → optional `Projects/<name>/` |
| Storage analyzer | Space per category (chart + metrics) |
| One-click undo | SQLite log with transaction ID, timestamp, old/new path |

## Safety

Dry run by default · never deletes · name collisions get `_1`, `_2` · every path must stay inside the chosen
folder · hidden/system files, symlinks, in-progress downloads and unreadable items are skipped · last-accessed
times are restored after reading, so scanning doesn't make old files look new.

## Build installers

Paths in the scripts are relative to the project root; they switch there automatically.

```bash
packaging\build.bat        # Windows  → dist\ClutterAI\ClutterAI.exe  (then packaging\installer.iss in Inno Setup)
bash packaging/build.sh    # macOS/Linux → dist/ClutterAI (and ClutterAI.app on macOS)
```

On GitHub: **Actions → build → Run workflow** builds all three OSes and uploads `ClutterAI-<OS>.zip`.
Pushing a tag such as `v1.0.0` also attaches the zips to a Release.

## Testing

```bash
python -m unittest discover -s tests -v          # from the project root
python tests/test_organizer.py --make-demo ~/demo   # create a messy sample folder
```

## Deploy online (Streamlit Community Cloud)

Main file path: `src/app.py`. Requirements: `requirements.txt`. In the app's **Settings → Secrets** add:

```toml
CLUTTERAI_ONLINE = "1"          # hides desktop "Local folder" mode on a public site
GROQ_API_KEY = "gsk_..."        # optional, enables AI (Streamlit exposes secrets as environment variables)
```

## Notes

- Streamlit has no native folder picker; desktop mode uses a path box plus a Browse button.
- HEIC images are categorized as Images but can't be perceptually hashed without extra plugins.
- Unsigned apps trigger Windows SmartScreen / macOS Gatekeeper warnings; that is expected without a code-signing certificate.
