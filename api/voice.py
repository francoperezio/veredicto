"""Speech to text through xAI. The audio goes out, the text comes back; nothing is stored."""
import os

import httpx

URL = "https://api.x.ai/v1/stt"
LANGS = {"es", "en", "pt", "fr", "de", "it"}       # format=true (digits for spoken numbers) needs the language


def available() -> bool:
    return bool(os.environ.get("XAI_API_KEY"))


def transcribe(data: bytes, filename: str, content_type: str, lang: str = "") -> str:
    form = {"model": "grok-voice-transcribe-2.0"}
    if lang[:2].lower() in LANGS:
        form.update(format="true", language=lang[:2].lower())
    r = httpx.post(URL, headers={"Authorization": f"Bearer {os.environ['XAI_API_KEY']}"}, data=form,
                   files={"file": (filename, data, content_type)}, timeout=60)   # the file field goes last, as xAI requires
    r.raise_for_status()
    return r.json()["text"].strip()
