"""
ai_helper.py - Optional AI hooks for ClutterAI (Smart Renaming + Document Recognition).

Design rules
------------
* Everything works with NO API key: rule-based logic is always the fallback.
* Nothing here ever raises to the caller; failures return None / the rule-based result.
* Privacy: AI is only used when the user explicitly enables it AND a key is present.
  Only the file NAME and a short text snippet (<= 1500 chars) are sent, never the file.

Environment variables
---------------------
    CLUTTERAI_PROVIDER   groq | gemini | openai | anthropic   (optional; auto-detected from keys)
    CLUTTERAI_MODEL      override the default model name (optional)
    GROQ_API_KEY         (free tier available)
    GEMINI_API_KEY       (or GOOGLE_API_KEY)
    OPENAI_API_KEY
    ANTHROPIC_API_KEY
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.request
from datetime import datetime
from typing import Optional

logger = logging.getLogger("clutterai.ai")

DOC_TYPES = ("Resume", "Invoice", "Certificate")

DEFAULT_MODELS = {
    "groq": "llama-3.1-8b-instant",   # if Groq retires it, set CLUTTERAI_MODEL to a current model
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-5-5",
}

# ----------------------------------------------------------------------------
# Provider plumbing
# ----------------------------------------------------------------------------


def _keys() -> dict:
    return {
        "groq": os.getenv("GROQ_API_KEY"),
        "gemini": os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"),
        "openai": os.getenv("OPENAI_API_KEY"),
        "anthropic": os.getenv("ANTHROPIC_API_KEY"),
    }


def active_provider() -> Optional[str]:
    """Return the provider that would be used, or None when no key is configured."""
    keys = _keys()
    wanted = (os.getenv("CLUTTERAI_PROVIDER") or "").strip().lower()
    if wanted in keys and keys[wanted]:
        return wanted
    for name in ("groq", "gemini", "openai", "anthropic"):
        if keys[name]:
            return name
    return None


def ai_available() -> bool:
    return active_provider() is not None


def _post_json(url: str, payload: dict, headers: dict, timeout: int = 15) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec - user-chosen provider
        return json.loads(resp.read().decode("utf-8"))


def call_llm(prompt: str) -> Optional[str]:
    """Send a short prompt to the configured provider. Returns text or None on ANY failure."""
    provider = active_provider()
    if not provider:
        return None
    key = _keys()[provider]
    model = os.getenv("CLUTTERAI_MODEL") or DEFAULT_MODELS[provider]
    try:
        if provider in ("openai", "groq"):  # Groq exposes an OpenAI-compatible endpoint
            url = ("https://api.groq.com/openai/v1/chat/completions" if provider == "groq"
                   else "https://api.openai.com/v1/chat/completions")
            data = _post_json(
                url,
                {"model": model, "max_tokens": 60,
                 "messages": [{"role": "user", "content": prompt}]},
                {"Authorization": f"Bearer {key}"})
            return data["choices"][0]["message"]["content"].strip()
        if provider == "anthropic":
            data = _post_json(
                "https://api.anthropic.com/v1/messages",
                {"model": model, "max_tokens": 60,
                 "messages": [{"role": "user", "content": prompt}]},
                {"x-api-key": key, "anthropic-version": "2023-06-01"})
            return data["content"][0]["text"].strip()
        if provider == "gemini":
            data = _post_json(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"contents": [{"parts": [{"text": prompt}]}]},
                {"x-goog-api-key": key})
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as exc:  # network, auth, quota, parsing... never crash the app
        logger.warning("AI call failed (%s): %s", provider, exc)
    return None


# ----------------------------------------------------------------------------
# Filename helpers
# ----------------------------------------------------------------------------


def safe_stem(text: str, max_len: int = 80) -> str:
    """Make a filesystem-safe stem: spaces -> '_', strip odd characters."""
    text = re.sub(r"\s+", "_", text.strip())
    text = re.sub(r"[^\w.\-]", "", text)
    text = re.sub(r"_+", "_", text).strip("._-")
    return text[:max_len] or "File"


def _valid_date(y: str, m: str, d: str) -> Optional[str]:
    try:
        return datetime(int(y), int(m), int(d)).strftime("%Y-%m-%d")
    except ValueError:
        return None


_PREFIX_LABELS = {"IMG": "Image", "PXL": "Photo", "DSC": "Photo", "MVIMG": "Image", "VID": "Video"}
_CAMERA_RE = re.compile(r"^(IMG|PXL|DSC|MVIMG|VID)[_-]?(\d{4})(\d{2})(\d{2})(?:[_-]?(\w+))?$", re.I)
_SHOT_RE = re.compile(
    r"^screen\s?shot[\s_-]*(\d{4})-(\d{2})-(\d{2})[\s_-]*(?:at)?[\s_-]*(\d{1,2})[.\-_:](\d{2})[.\-_:](\d{2})",
    re.I)


# ----------------------------------------------------------------------------
# Document recognition
# ----------------------------------------------------------------------------

_NAME_PATTERNS = {
    "Resume": r"\b(resume|curriculum vitae|cv)\b",
    "Invoice": r"\b(invoice|receipt|tax invoice)\b",
    "Certificate": r"\b(certificate|certification|diploma)\b",
}
_TEXT_PATTERNS = {
    "Resume": r"\b(resume|curriculum vitae|work experience|professional summary)\b",
    "Invoice": r"\b(invoice|receipt|amount due|bill to)\b",
    "Certificate": r"\b(certificate of|this is to certify|certification)\b",
}


def rule_based_doc_type(filename: str, text: str = "") -> Optional[str]:
    """Detect CV/resume, invoice or certificate from filename (and optional text snippet)."""
    name = re.sub(r"[_\-.]+", " ", os.path.splitext(filename)[0]).lower()
    for doc_type, pattern in _NAME_PATTERNS.items():
        if re.search(pattern, name):
            return doc_type
    if text:
        low = text.lower()
        for doc_type, pattern in _TEXT_PATTERNS.items():
            if re.search(pattern, low):
                return doc_type
    return None


def recognize_document(filename: str, text: str = "", use_ai: bool = False) -> Optional[str]:
    """
    Document Recognition. Rule-based first; if it finds nothing and AI is enabled,
    ask the LLM to pick one of DOC_TYPES (or NONE). AI HOOK: swap in any model here.
    """
    found = rule_based_doc_type(filename, text)
    if found or not (use_ai and ai_available()):
        return found
    answer = call_llm(
        "Classify this document as exactly one of: Resume, Invoice, Certificate, NONE.\n"
        f"Filename: {filename}\nText snippet: {text[:1500]}\nReply with one word only.")
    if answer:
        word = re.sub(r"[^A-Za-z]", "", answer.split()[0]).capitalize()
        if word in DOC_TYPES:
            return word
    return None


# ----------------------------------------------------------------------------
# Smart renaming
# ----------------------------------------------------------------------------


def rule_based_rename(filename: str, doc_type: Optional[str] = None) -> str:
    """
    Examples:
        IMG_20261208_1234.jpg                -> Image_2026-12-08_1234.jpg
        Screenshot 2026-12-08 at 10.11.12.png -> Screenshot_2026-12-08_10-11-12.png
        my cv final (1).pdf                   -> Resume_my_cv_final_1.pdf
    """
    stem, ext = os.path.splitext(filename)
    ext = ext.lower()

    m = _CAMERA_RE.match(stem)
    if m:
        date = _valid_date(m.group(2), m.group(3), m.group(4))
        if date:
            label = _PREFIX_LABELS[m.group(1).upper()]
            rest = f"_{safe_stem(m.group(5))}" if m.group(5) else ""
            return f"{label}_{date}{rest}{ext}"

    m = _SHOT_RE.match(stem)
    if m:
        date = _valid_date(m.group(1), m.group(2), m.group(3))
        if date:
            return f"Screenshot_{date}_{int(m.group(4)):02d}-{m.group(5)}-{m.group(6)}{ext}"

    new_stem = safe_stem(stem)
    if doc_type and doc_type.lower() not in new_stem.lower():
        new_stem = f"{doc_type}_{new_stem}"
    return f"{new_stem}{ext}"


def smart_rename(filename: str, doc_type: Optional[str] = None, text: str = "",
                 use_ai: bool = False) -> str:
    """
    Smart Renaming. Tries the LLM (if enabled + key present) for a short descriptive name,
    otherwise uses deterministic rules. Always returns a safe filename with the original extension.
    """
    fallback = rule_based_rename(filename, doc_type)
    if not (use_ai and ai_available() and text.strip()):
        return fallback
    ext = os.path.splitext(filename)[1].lower()
    answer = call_llm(
        "Suggest a concise, descriptive filename (max 6 words, no extension, use Title_Case_With_Underscores) "
        f"for this file.\nCurrent name: {filename}\nText snippet: {text[:1500]}\nReply with the name only.")
    if answer:
        stem = safe_stem(answer.splitlines()[0].strip().strip("`'\""), max_len=60)
        if len(stem) >= 3:
            return f"{stem}{ext}"
    return fallback
