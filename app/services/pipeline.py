from __future__ import annotations

import logging
from pathlib import Path

from ..store import update_job
from ..config import settings
from .audio_analysis import analyze_audio
from .arrangement import build_arrangement
from .render import render_midi, render_wav
from .mix import inspect_audio, mix_vocal_and_instrument

logger = logging.getLogger("melodymate.pipeline")


def _require_file(path: Path, label: str) -> None:
    if not path.is_file() or path.stat().st_size <= 44:
        raise RuntimeError(f"{label} was not created or is empty: {path.name}")


def run_job(
    job_id: str,
    vocal_path: Path,
    lyrics: str,
    instrument: str,
    requested_key: str | None,
    style: str,
) -> None:
    try:
        _require_file(vocal_path, "Uploaded vocal")
        logger.info(
            "job=%s started instrument=%s upload_bytes=%s",
            job_id, instrument, vocal_path.stat().st_size,
        )
        update_job(
            job_id,
            state="analyzing",
            progress=15,
            message="Analyzing vocal audio",
        )
        analysis = analyze_audio(
            vocal_path,
            lyrics,
            progress_callback=lambda value: update_job(
                job_id,
                state="analyzing",
                progress=value,
                message=(
                    "Decoding vocal audio" if value <= 20
                    else "Analyzing pitch, key and tempo"
                ),
            ),
        )
        logger.info(
            "job=%s analysis_complete duration=%s key=%s bpm=%s warning=%s",
            job_id, analysis.get("duration_seconds"), analysis.get("key"),
            analysis.get("bpm"), analysis.get("warning"),
        )
        update_job(
            job_id,
            analysis=analysis,
            state="arranging",
            progress=40,
            message="Building chord arrangement",
        )

        result_dir = settings.storage_dir / "results" / job_id
        result_dir.mkdir(parents=True, exist_ok=True)
        midi_path = result_dir / "accompaniment.mid"
        backing_wav = result_dir / "backing-only.wav"
        mixed_wav = result_dir / "vocal-plus-accompaniment.wav"
        mp3_path = result_dir / "vocal-plus-accompaniment.mp3"

        arrangement = build_arrangement(analysis, instrument, requested_key, style)
        logger.info(
            "job=%s arrangement_ready bars=%s bpm=%s chords=%s",
            job_id, len(arrangement.get("chords") or []),
            arrangement.get("bpm"), (arrangement.get("chords") or [])[:8],
        )
        update_job(
            job_id,
            state="rendering",
            progress=55,
            message=f"Rendering {instrument} accompaniment",
        )
        render_midi(arrangement, midi_path)
        _require_file(midi_path, "MIDI arrangement")
        logger.info("job=%s midi_rendered bytes=%s", job_id, midi_path.stat().st_size)

        rendered_wav = render_wav(midi_path, backing_wav)
        if rendered_wav is None:
            raise RuntimeError(
                "Acoustic guitar audio rendering is unavailable: FluidSynth or "
                "the General MIDI SoundFont was not found. No vocal-only MP3 "
                "will be marked as completed."
            )
        _require_file(backing_wav, "Instrument backing track")

        vocal_check = inspect_audio(vocal_path)
        backing_check = inspect_audio(backing_wav)
        logger.info(
            "job=%s vocal_check=%s backing_check=%s",
            job_id, vocal_check, backing_check,
        )
        if backing_check["rms_dbfs"] < -65.0:
            raise RuntimeError(
                "Rendered backing track is silent "
                f"(RMS {backing_check['rms_dbfs']} dBFS)."
            )

        # Keep the backing at least 6 dB below the original vocal RMS where
        # possible. Never raise the configured starting gain above 0.40.
        level_difference = (
            vocal_check["rms_dbfs"] - 6.0 - backing_check["rms_dbfs"]
        )
        balance_gain = min(0.40, 10.0 ** (level_difference / 20.0))
        balance_gain = max(0.02, balance_gain)
        logger.info(
            "job=%s mix_gain=%.4f vocal_to_backing_target_db=6",
            job_id, balance_gain,
        )

        update_job(
            job_id,
            state="mixing",
            progress=78,
            message="Mixing original vocal with instrument backing",
        )
        mix_vocal_and_instrument(vocal_path, backing_wav, mixed_wav, instrument_gain=balance_gain)
        mix_vocal_and_instrument(vocal_path, backing_wav, mp3_path, instrument_gain=balance_gain)
        _require_file(mixed_wav, "Mixed WAV")
        _require_file(mp3_path, "Mixed MP3")

        mixed_check = inspect_audio(mixed_wav)
        mp3_check = inspect_audio(mp3_path)
        logger.info(
            "job=%s mixed_check=%s mp3_check=%s",
            job_id, mixed_check, mp3_check,
        )
        if mixed_check["rms_dbfs"] < -55.0 or mp3_check["rms_dbfs"] < -55.0:
            raise RuntimeError(
                "The vocal + backing mix is unexpectedly quiet "
                f"(WAV RMS {mixed_check['rms_dbfs']} dBFS; "
                f"MP3 RMS {mp3_check['rms_dbfs']} dBFS)."
            )
        if mixed_check["peak_dbfs"] >= 0.0 or mp3_check["peak_dbfs"] >= 0.0:
            raise RuntimeError(
                "Mixed output peak must remain below 0 dBFS "
                f"(WAV {mixed_check['peak_dbfs']} dBFS; "
                f"MP3 {mp3_check['peak_dbfs']} dBFS)."
            )
        if abs(mp3_check["duration_seconds"] - analysis["duration_seconds"]) > 2.0:
            raise RuntimeError(
                "The exported MP3 duration does not match the uploaded vocal."
            )

        results = {
            "midi": str(midi_path),
            "backing_wav": str(backing_wav),
            "wav": str(mixed_wav),
            "mp3": str(mp3_path),
            "arrangement": arrangement,
            "audio_checks": {
                "original_vocal": vocal_check,
                "backing": backing_check,
                "mixed_wav": mixed_check,
                "mixed_mp3": mp3_check,
                "instrument_gain": round(balance_gain, 4),
                "target_vocal_backing_gap_db": 6.0,
            },
        }
        if analysis.get("warning"):
            results["analysis_warning"] = analysis["warning"]

        update_job(
            job_id,
            state="completed",
            progress=100,
            message="Vocal + backing MP3 is ready",
            results=results,
        )
        logger.info("job=%s completed mp3_bytes=%s", job_id, mp3_path.stat().st_size)
    except Exception as exc:
        logger.exception("job=%s failed: %s", job_id, exc)
        update_job(
            job_id,
            state="failed",
            progress=100,
            message="Audio generation failed",
            error=f"{type(exc).__name__}: {exc}",
        )
