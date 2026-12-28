from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any


SPACE_ID = "facebook/MusicGen"


def _audio_path(value: Any) -> Path | None:
    """Extract a local audio filepath from Gradio's audio result shape."""
    if isinstance(value, str):
        path = Path(value)
        return path if path.is_file() else None
    if isinstance(value, dict):
        for key in ("path", "name"):
            candidate = value.get(key)
            if isinstance(candidate, str):
                path = Path(candidate)
                if path.is_file():
                    return path
        for child in value.values():
            found = _audio_path(child)
            if found:
                return found
    if isinstance(value, (list, tuple)):
        for child in value:
            found = _audio_path(child)
            if found:
                return found
    return None


def generate_musicgen_preview(vocal_path: Path, prompt: str, output_path: Path) -> Path:
    """
    Generate a short (15-second) accompaniment preview using the public
    facebook/MusicGen ZeroGPU Space. This is intentionally separate from the
    production job pipeline: the model may add vocal-like sounds and does not
    guarantee exact melody preservation or a full-song arrangement.
    """
    token = os.getenv("HF_TOKEN", "").strip()
    if not token:
        raise RuntimeError("HF_TOKEN is not configured on the backend")

    try:
        from gradio_client import Client, handle_file
    except ImportError as exc:
        raise RuntimeError("gradio_client is not installed") from exc

    client = Client(SPACE_ID, hf_token=token)
    result = client.predict(
        str(prompt or "Instrumental accompaniment only, no singing or vocals"),
        handle_file(str(vocal_path)),
        api_name="/predict_batched",
    )
    generated = _audio_path(result)
    if generated is None:
        raise RuntimeError("MusicGen Space returned no downloadable audio file")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(generated, output_path)
    if not output_path.is_file() or output_path.stat().st_size <= 44:
        raise RuntimeError("MusicGen returned an empty audio file")
    return output_path
