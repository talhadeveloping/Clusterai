# ClutterAI — project context (read this first, humans and AI coding tools)

Give this file to Antigravity / Codex / Claude Code / ChatGPT before asking for changes, and work **one small step at a time**:
plan → build one thing → run the tests → review → only then the next step.

## The idea
A local-first desktop app (plus an upload-based online demo) that scans a messy folder (Downloads, Desktop…), understands
each file, shows a PREVIEW plan, and only after the user approves moves files into `Organized_ClutterAI/`. Every move is
logged so one click undoes it. **Nothing is ever deleted.** AI is an optional helper on top of rules; the app must work
with no API key and no internet.

## Agent loop (keep this shape)
Scan → Analyze (rules + optional AI) → Plan → Human approval (dry run is the default) → Act (move) → Log (SQLite) → Undo.
The AI may suggest names, document types and topics. It must never move files by itself.

## Structure (imports are flat inside `src/`)
```
src/organizer.py      engine: scan, hash, categorize, duplicates, similar images, plan, move, undo. NO UI code.
src/ai_helper.py      optional AI (Groq/Gemini/OpenAI/Claude), rule fallbacks, .env loader, per-scan call budget.
src/app.py            Streamlit UI (online mode = upload + ZIP download; desktop mode = real folder).
src/launcher.py       desktop entry (native window); src/folder_picker.py = Browse dialog; src/demo_data.py = sample files.
tests/                python -m unittest discover -s tests -v
packaging/            build.bat, build.sh, installer.iss (PyInstaller; paths are relative to the project root)
.github/workflows/    build.yml (3 OS builds + releases), smoke-test.yml (starts the packaged app, takes screenshots)
```

## Rules for any change
1. Never delete user files; every path stays inside the chosen root; failures are logged, never fatal.
2. No API key ⇒ everything still works (rule-based). `call_llm` never raises. Send only file name + ≤1500-char snippet.
3. All AI calls share one per-scan budget (`Options.ai_max_calls`) to protect free quotas.
4. Keep `organizer.py` free of Streamlit imports so it stays unit-testable.
5. Run `python -m unittest discover -s tests -v` before every commit. Add a test for each new behavior.
6. `.env` holds secrets and is git-ignored. Copy `.env.example` to `.env`.

## Done
Scanning, categories, SHA-256 duplicates, similar photos, screenshots, document types (resume/invoice/certificate),
**content-based topic folders (rules, or AI)**, smart renaming, old files, project hints, storage analyzer, dry run,
undo, online upload demo with ZIP download, desktop packaging for Windows/macOS/Linux, AI hooks for 4 providers.

## Next steps (one at a time)
1. Test the packaged desktop app on real Windows/macOS machines (window, Browse button, undo).
2. "Ask my files": split document text into chunks and answer questions with sources (RAG).
3. Local LLM option (Ollama) so no data leaves the computer.
4. Watch-folder mode: propose a plan when new files arrive.
5. Signed installers; a fully custom desktop UI (PySide6/Tauri) if the Streamlit look is not enough.
