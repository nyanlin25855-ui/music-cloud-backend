from __future__ import annotations
from pathlib import Path
from ..store import update_job
from ..config import settings
from .audio_analysis import analyze_audio
from .arrangement import build_arrangement
from .render import render_midi, render_wav
from .mix import inspect_audio, mix_vocal_and_instrument


def run_job(job_id: str, vocal_path: Path, lyrics: str, instrument: str, requested_key: str | None, style: str) -> None:
    try:
        update_job(job_id, state="analyzing", progress=15, message="Analyzing vocal audio")
        analysis = analyze_audio(
            vocal_path,
            lyrics,
            progress_callback=lambda value: update_job(
                job_id, state="analyzing", progress=value,
                message="Reading and analyzing vocal audio"
            ),
        )
        update_job(job_id, analysis=analysis, state="arranging", progress=40, message="Building chord arrangement")
        arrangement = build_arrangement(analysis, instrument, requested_key, style)
        result_dir = settings.storage_dir / "results" / job_id
        result_dir.mkdir(parents=True, exist_ok=True)
        midi_path = result_dir / "accompaniment.mid"
        update_job(job_id, state="rendering", progress=55, message="Rendering instrument arrangement")
        render_midi(arrangement, midi_path)

        backing_wav = result_dir / "backing-only.wav"
        mixed_wav = result_dir / "vocal-plus-accompaniment.wav"
        mp3_path = result_dir / "vocal-plus-accompaniment.mp3"
        rendered_wav = render_wav(midi_path, backing_wav)

        results = {
            "midi": str(midi_path),
            "backing_wav": str(rendered_wav) if rendered_wav else None,
            "wav": None,
            "mp3": None,
            "arrangement": arrangement,
            "audio_checks": {},
        }
        if rendered_wav:
            backing_check = inspect_audio(backing_wav)
            results["audio_checks"]["backing"] = backing_check
            if backing_check["rms_dbfs"] < -65.0:
                raise RuntimeError(
                    "Rendered backing track is effectively silent "
                    f"(RMS {backing_check['rms_dbfs']} dBFS); refusing to export a vocal-only mix."
                )

            update_job(job_id, state="mixing", progress=78, message="Mixing original vocal with backing music")
            mix_vocal_and_instrument(vocal_path, backing_wav, mixed_wav)
            mix_vocal_and_instrument(vocal_path, backing_wav, mp3_path)
            mixed_check = inspect_audio(mixed_wav)
            results["audio_checks"]["mixed"] = mixed_check
            if mixed_check["rms_dbfs"] < -55.0:
                raise RuntimeError(
                    "Mixed audio level is unexpectedly low "
                    f"(RMS {mixed_check['rms_dbfs']} dBFS)."
                )
            results.update({"wav": str(mixed_wav), "mp3": str(mp3_path)})
        else:
            results["message"] = "MIDI created. Install FluidSynth and configure SOUNDFONT_PATH for WAV/MP3 rendering."
        update_job(job_id, state="completed", progress=100, message="Completed", results=results)
    except Exception as exc:
        update_job(job_id, state="failed", progress=100, message="Failed", error=str(exc))
