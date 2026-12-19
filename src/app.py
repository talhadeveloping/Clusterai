"""
app.py - ClutterAI Streamlit UI.   Run from the project root with:  streamlit run src/app.py
All heavy lifting lives in organizer.py; this file only handles the interface.
"""
from __future__ import annotations

import logging
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import ai_helper
import folder_picker
import organizer as org

# Set CLUTTERAI_ONLINE=1 on a public deployment: hides "Local folder" mode (it would expose the server's own files).
ONLINE = os.getenv("CLUTTERAI_ONLINE", "").strip().lower() in ("1", "true", "yes")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

st.set_page_config(page_title="ClutterAI", page_icon="🧹", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.6rem;max-width:1250px}
.hero{padding:26px 32px;border-radius:20px;background:linear-gradient(135deg,#14b8a6 0%,#4f46e5 100%);color:#fff;margin-bottom:14px}
.hero h1{margin:0;font-size:2rem;color:#fff;padding:0}
.hero p{margin:.4rem 0 0;font-size:1.05rem;color:#f1f5f9}
div[data-testid="stMetric"]{background:rgba(99,102,241,.08);border:1px solid rgba(99,102,241,.25);border-radius:14px;padding:14px 16px}
.stButton>button,.stDownloadButton>button{border-radius:12px;font-weight:600}
button[data-baseweb="tab"]{font-weight:600}
</style>
<div class="hero"><h1>🧹 ClutterAI — Your Personal Digital Organizer</h1>
<p>Scan · Understand (rules + AI) · Organize · Undo anytime</p></div>""", unsafe_allow_html=True)
st.caption("Local-first and privacy-safe. Nothing is deleted, nothing moves until you say so, and every run can be undone.")

# ---------------------------------------------------------------- sidebar
default_dir = Path.home() / "Downloads"
if not default_dir.exists():
    default_dir = Path.home()

with st.sidebar:
    st.header("1. Choose files")
    mode = st.radio("Mode", ["Upload files (works online)"] if ONLINE
                    else ["Upload files (works online)", "Local folder (desktop)"],
                    help="Online/cloud demo: upload files and download the organized ZIP. "
                         "Desktop: organize a real folder on this computer.")
    if mode.startswith("Upload"):
        # Each browser session gets its own private temp folder; nothing touches the server's real files.
        if "work_dir" not in st.session_state or not Path(st.session_state["work_dir"]).is_dir():
            st.session_state["work_dir"] = tempfile.mkdtemp(prefix="clutterai_")
        work_dir = Path(st.session_state["work_dir"])

        def reset_work_dir() -> None:
            shutil.rmtree(work_dir, ignore_errors=True)
            work_dir.mkdir(parents=True, exist_ok=True)
            st.session_state.pop("result", None)

        uploads = st.file_uploader("Drop files here", accept_multiple_files=True)
        sig = [(u.name, u.size) for u in uploads] if uploads else []
        if sig and sig != st.session_state.get("upload_sig"):
            reset_work_dir()
            for u in uploads:
                (work_dir / Path(u.name).name).write_bytes(u.getbuffer())
            st.session_state["upload_sig"] = sig
        if st.button("🎲 Load sample messy files"):
            try:
                from demo_data import make_demo_folder
                reset_work_dir()
                make_demo_folder(work_dir)
                st.session_state["upload_sig"] = None
            except Exception as exc:
                st.error(f"Could not create sample files: {exc}")
        folder = str(work_dir)
        st.caption(f"{sum(1 for p in work_dir.iterdir() if p.is_file())} file(s) loaded in this session.")
    else:
        st.session_state.setdefault("folder_input", str(default_dir))

        def browse() -> None:
            chosen = folder_picker.pick_folder()
            if chosen:
                st.session_state["folder_input"] = chosen

        folder = st.text_input("Folder to organize", key="folder_input",
                               help="Type/paste a path or use Browse. Files stay inside this folder.")
        st.button("📂 Browse…", on_click=browse)
    st.header("2. Settings")
    recursive = st.checkbox("Include sub-folders", value=False)
    similar_threshold = st.slider("Similar-photo sensitivity (higher = looser)", 0, 16, 6)
    old_days = st.number_input("Old file = not used for (days)", 30, 3650, 180, step=30)
    group_projects = st.checkbox("Move project-like groups to Projects/", value=False)
    smart_rename = st.checkbox("Suggest smart file names", value=True)
    topic_sort = st.checkbox("Group documents by topic (reads content)", value=True,
                             help="Reads the first page of PDFs/documents and files them under Finance, Education, Work… "
                                  "Uses AI when enabled below, keyword rules otherwise.")
    ai_ok = ai_helper.ai_available()
    use_ai = st.checkbox("Use AI for renaming / document recognition", value=False, disabled=not ai_ok,
                         help="Sends only the file name + a short text snippet to your configured provider.")
    st.caption(f"AI provider: **{ai_helper.active_provider()}**" if ai_ok
               else "No AI key found — using rule-based logic (fully functional).")
    if not org.IMAGEHASH_OK:
        st.caption("ℹ️ `imagehash` not installed — using built-in fallback hash.")
    if not org.PIL_OK:
        st.warning("Pillow not installed: image analysis disabled.")

root_path = Path(folder).expanduser()
folder_ok = root_path.is_dir()
if not folder_ok:
    st.error(f"Folder not found: {folder}")

tab_preview, tab_storage, tab_undo = st.tabs(["🔍 Scan & Preview", "📊 Storage Analyzer", "↩️ History & Undo"])

# ---------------------------------------------------------------- scan
with tab_preview:
    if st.button("🔍 Scan folder", type="primary", disabled=not folder_ok):
        opts = org.Options(similar_threshold=similar_threshold, old_days=int(old_days),
                           group_projects=group_projects, smart_rename=smart_rename,
                           use_ai=use_ai, recursive=recursive, topic_sort=topic_sort)
        bar = st.progress(0.0, text="Scanning...")

        def on_progress(done: int, total: int, msg: str) -> None:
            bar.progress(min(done / total, 1.0) if total else 0.0, text=msg[:90])

        try:
            result = org.analyze_folder(str(root_path), opts, on_progress)
            st.session_state["result"] = result
            st.session_state.pop("last_txn", None)
        except Exception as exc:
            st.error(f"Scan failed: {exc}")
        finally:
            bar.empty()

    result = st.session_state.get("result")
    if result and result.root != str(root_path.resolve() if folder_ok else root_path):
        st.info("Folder changed since the last scan — press **Scan folder** again.")
        result = None

    if result:
        records = result.records
        if result.errors:
            with st.expander(f"⚠️ {len(result.errors)} item(s) skipped (inaccessible)"):
                st.write("\n".join(result.errors))
        if not records:
            st.success("No files to organize here. 🎉")
        else:
            counts = {}
            for r in records:
                counts[r.category] = counts.get(r.category, 0) + 1
            c = st.columns(5)
            c[0].metric("Files found", len(records))
            c[1].metric("Total size", org.human_size(sum(r.size for r in records)))
            c[2].metric("Duplicates", counts.get("Duplicates", 0))
            c[3].metric("Similar images", counts.get("Similar_Images", 0))
            c[4].metric("Old files", counts.get("Old_Files", 0))
            projects = sorted({r.project for r in records if r.project})
            if projects:
                st.info("📁 Project suggestions: " + ", ".join(projects) +
                        ("" if group_projects else "  (enable *Move project-like groups* in the sidebar and rescan to use them)"))

            rel_out = org.OUTPUT_DIR_NAME
            df = pd.DataFrame([{
                "Include": True,
                "File": r.name,
                "Category": r.category,
                "Duplicate status": r.dup_status,
                "Doc type": r.doc_type or "",
                "Topic": r.topic or "",
                "Project": r.project or "",
                "Size": org.human_size(r.size),
                "Proposed path": f"{rel_out}/{r.dest_folder}/{r.suggested_name}",
                "Suggested name": r.suggested_name,
                "Last used": datetime.fromtimestamp(r.last_used).strftime("%Y-%m-%d"),
            } for r in records])
            st.subheader("Preview")
            st.caption("Untick *Include* to leave a file where it is.")
            edited = st.data_editor(
                df, hide_index=True, use_container_width=True, height=420, key="preview_table",
                column_config={"Include": st.column_config.CheckboxColumn(width="small")},
                disabled=[c for c in df.columns if c != "Include"])

            skip_cats = st.multiselect("Skip whole categories", sorted(counts), default=[])
            chosen = [r for i, r in enumerate(records)
                      if bool(edited.loc[i, "Include"]) and r.category not in skip_cats]
            plan = org.build_plan(chosen, result.root)

            st.divider()
            dry_run = st.toggle("Dry run (preview only — no files will be moved)", value=True)
            confirm = True
            if not dry_run:
                confirm = st.checkbox(f"I reviewed the preview and want to move {len(plan)} file(s) "
                                      f"into '{rel_out}'.")
            if st.button("🗂️ Organize My Files", disabled=not plan or not confirm):
                bar = st.progress(0.0, text="Working...")
                res = org.execute_plan(plan, result.root, dry_run=dry_run,
                                       progress=lambda d, t, m: bar.progress(min(d / t, 1.0), text=m[:90]))
                bar.empty()
                if dry_run:
                    st.success(f"Dry run complete — {len(res.moved)} file(s) WOULD be moved. Nothing was changed. "
                               "Turn off *Dry run* to apply.")
                    st.dataframe(pd.DataFrame(res.moved, columns=["From", "To"]), hide_index=True,
                                 use_container_width=True)
                else:
                    st.success(f"Moved {len(res.moved)} file(s). Transaction `{res.txn_id}` saved — "
                               "use the **History & Undo** tab to revert. ⬇️ Your download is just below.")
                    if res.failed:
                        st.warning(f"{len(res.failed)} file(s) could not be moved (locked or in use).")
                        st.dataframe(pd.DataFrame(res.failed, columns=["File", "Reason"]), hide_index=True)
                    st.session_state.pop("result", None)  # scan is stale after moving
    else:
        st.info("Pick a folder in the sidebar and press **Scan folder**. Nothing will be moved yet.")

# ---------------------------------------------------------------- storage analyzer
with tab_storage:
    result = st.session_state.get("result")
    if not result or not result.records:
        st.info("Run a scan to see storage usage per category.")
    else:
        usage = org.storage_by_category(result.records)
        sdf = pd.DataFrame([{"Category": k, "Files": v["files"], "Size (MB)": round(v["bytes"] / 1048576, 2)}
                            for k, v in usage.items()]).sort_values("Size (MB)", ascending=False)
        total = sum(v["bytes"] for v in usage.values())
        dup_bytes = usage.get("Duplicates", {}).get("bytes", 0)
        m = st.columns(3)
        m[0].metric("Total scanned", org.human_size(total))
        m[1].metric("Duplicate space", org.human_size(dup_bytes))
        m[2].metric("Old files space", org.human_size(usage.get("Old_Files", {}).get("bytes", 0)))
        st.bar_chart(sdf.set_index("Category")["Size (MB)"])
        st.dataframe(sdf, hide_index=True, use_container_width=True)

# ---------------------------------------------------------------- undo
with tab_undo:
    if not folder_ok:
        st.info("Select a valid folder first.")
    else:
        txns = org.list_transactions(str(root_path))
        if not txns:
            st.info("No ClutterAI history for this folder yet.")
        else:
            st.dataframe(pd.DataFrame(txns), hide_index=True, use_container_width=True)
            applied = [t["txn_id"] for t in txns if t["status"] == "applied"]
            col1, col2 = st.columns(2)
            if col1.button("↩️ One-Click Undo (latest)", type="primary", disabled=not applied):
                res = org.undo_transaction(str(root_path))
                st.success(f"Restored {res.restored} file(s) from `{res.txn_id}`.")
                if res.failed:
                    st.warning(f"{len(res.failed)} file(s) could not be restored.")
                    st.dataframe(pd.DataFrame(res.failed, columns=["File", "Reason"]), hide_index=True)
                st.session_state.pop("result", None)
            picked = col2.selectbox("…or undo a specific transaction", applied) if applied else None
            if picked and col2.button("Undo selected"):
                res = org.undo_transaction(str(root_path), picked)
                st.success(f"Restored {res.restored} file(s) from `{res.txn_id}`.")
                st.session_state.pop("result", None)

# ---------------------------------------------------------------- download (online mode)
# Rendered LAST so it reflects an Organize / Undo that happened earlier in this same script run.
with tab_preview:
    if mode.startswith("Upload"):
        out_dir = Path(folder) / org.OUTPUT_DIR_NAME
        if out_dir.is_dir() and any(p.is_file() for p in out_dir.rglob("*") if p.name != org.LOG_DB_NAME):
            st.divider()
            st.success("Organized files are ready to download.")
            st.download_button("⬇️ Download organized files (ZIP)", data=org.zip_folder_bytes(out_dir),
                               file_name="ClutterAI_Organized.zip", mime="application/zip", key="dl_zip")
            st.caption("Not happy? Use the **History & Undo** tab to restore everything, then download again.")
