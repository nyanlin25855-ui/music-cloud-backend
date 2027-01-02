from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ..config import settings


def _find_soundfont() -> Path | None:
    candidates = [
        settings.soundfont_path,
        os.getenv("SOUNDFONT_PATH"),
        "/usr/share/sounds/sf2/FluidR3_GM.sf2",
        "/usr/share/sounds/sf2/default-GM.sf2",
        "/usr/share/soundfonts/default.sf2",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    for root in (Path("/usr/share/sounds"), Path("/usr/share/soundfonts")):
        if root.exists():
            found = list(root.rglob("*.sf2"))
            if found:
                return found[0]
    return None


def render_midi(arrangement: dict, output: Path) -> Path:
    import pretty_midi

    bpm = max(40.0, min(220.0, float(arrangement.get("bpm") or 80)))
    pm = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    instrument = str(arrangement.get("instrument") or "guitar").lower()
    guitar_mode = "guitar" in instrument
    if not guitar_mode:
        raise ValueError("MelodyMate currently renders acoustic guitar accompaniment only")

    # GM program 25: Steel-string acoustic guitar. FluidSynth supplies the
    # sampled instrument timbre; no oscillator/sine-wave instrument is used.
    main = pretty_midi.Instrument(
        program=pretty_midi.instrument_name_to_program("Acoustic Guitar (steel)"),
        name="Acoustic Guitar",
    )
    chords = arrangement.get("chords") or ["C", "G", "Am", "F"]
    bar = max(1.0, float(arrangement.get("bar_seconds") or (240.0 / bpm)))
    beat = bar / 4.0
    t = 0.0
    sections = arrangement.get("section_by_bar") or []

    for bar_index, chord in enumerate(chords):
        section = sections[bar_index] if bar_index < len(sections) else "verse"
        velocity_scale = {
            "intro": 0.62, "verse": 0.78, "pre_chorus": 0.88,
            "chorus": 1.0, "bridge": 0.72, "outro": 0.58,
        }.get(section, 0.78)
        tones = chord_to_midi(chord)
        # Compact guitar voicing: keep chord tones in a playable register.
        root = tones[0]
        third = tones[1] if len(tones) > 1 else root + 4
        fifth = tones[2] if len(tones) > 2 else root + 7
        octave = root + 12
        voicing = [max(45, root - 12), max(48, third - 12), max(52, fifth - 12), min(76, octave)]
        voicing = [max(40, min(78, note)) for note in voicing]

        if section in ("intro", "verse", "bridge", "outro"):
            # Fingerpicked 4/4 pattern: alternating bass, then upper strings.
            # Staggered notes and short natural gaps avoid organ-like sustain.
            pattern = [
                (0.00, 0, 0.82), (0.50, 2, 0.42),
                (1.00, 1, 0.48), (1.50, 2, 0.40),
                (2.00, 0, 0.76), (2.50, 3, 0.48),
                (3.00, 1, 0.48), (3.50, 2, 0.40),
            ]
            if section in ("intro", "outro"):
                pattern = [(0.0, 0, 0.8), (1.0, 2, 0.42),
                           (2.0, 1, 0.46), (3.0, 2, 0.40)]
            for beat_pos, tone_index, strength in pattern:
                start = t + beat_pos * beat
                velocity = int(82 * velocity_scale * strength / 0.82)
                main.notes.append(pretty_midi.Note(
                    velocity=max(28, min(105, velocity)),
                    pitch=voicing[tone_index],
                    start=start,
                    end=start + beat * (0.42 if section not in ("intro", "outro") else 0.62),
                ))
        else:
            # Down/up strumming. Each chord stroke is a small low-to-high
            # string rake (about 14 ms), not a simultaneous block chord.
            if section == "pre_chorus":
                stroke_beats = (0.0, 1.0, 2.0, 3.0)
                base_velocity = 55
            else:
                stroke_beats = (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5)
                base_velocity = 64
            for stroke_index, beat_pos in enumerate(stroke_beats):
                downstroke = stroke_index % 2 == 0
                string_order = range(len(voicing)) if downstroke else range(len(voicing) - 1, -1, -1)
                for strum_index, tone_index in enumerate(string_order):
                    start = t + beat_pos * beat + strum_index * 0.014
                    accent = 1.12 if stroke_index in (0, 4) else (0.78 if not downstroke else 0.92)
                    velocity = int(base_velocity * velocity_scale * accent)
                    main.notes.append(pretty_midi.Note(
                        velocity=max(30, min(108, velocity)),
                        pitch=voicing[tone_index],
                        start=start,
                        end=start + beat * (0.30 if section == "pre_chorus" else 0.25),
                    ))
        t += bar

    pm.instruments.append(main)
    output.parent.mkdir(parents=True, exist_ok=True)
    pm.write(str(output))
    return output


def render_wav(midi_path: Path, output: Path) -> Path | None:
    fluidsynth = shutil.which("fluidsynth")
    soundfont = _find_soundfont()
    if not fluidsynth or not soundfont:
        return None

    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        fluidsynth, "-ni", "-g", "0.85",
        "-o", "synth.cpu-cores=1",
        "-o", "synth.polyphony=64",
        "-o", "synth.chorus.active=0",
        "-o", "synth.reverb.active=1",
        str(soundfont), str(midi_path),
        "-F", str(output), "-r", "44100",
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=420)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "No FluidSynth diagnostic output").strip()
        raise RuntimeError(f"FluidSynth render failed: {detail[-1200:]}") from exc
    except subprocess.TimeoutExpired as exc:
        detail = exc.stderr if isinstance(exc.stderr, str) else "render exceeded 420 seconds"
        raise RuntimeError(f"FluidSynth render timed out: {detail[-800:]}") from exc
    if not output.exists() or output.stat().st_size <= 44:
        raise RuntimeError("FluidSynth produced an empty backing track")
    return output


def chord_to_midi(chord: str) -> list[int]:
    """Convert common pop chord symbols into MIDI chord tones."""
    names = {
        "C": 60, "C#": 61, "Db": 61, "D": 62, "D#": 63, "Eb": 63,
        "E": 64, "F": 65, "F#": 66, "Gb": 66, "G": 67, "G#": 68,
        "Ab": 68, "A": 69, "A#": 70, "Bb": 70, "B": 71,
    }
    symbol = str(chord or "C").strip()
    root = symbol[:2] if len(symbol) > 1 and symbol[1] in "#b" else symbol[:1]
    suffix = symbol[len(root):].lower()
    base = names.get(root, 60)
    if suffix.startswith("maj7"):
        intervals = (0, 4, 7, 11)
    elif suffix.startswith(("m7", "min7")):
        intervals = (0, 3, 7, 10)
    elif suffix.startswith(("m", "min")):
        intervals = (0, 3, 7, 12)
    elif suffix.startswith("7"):
        intervals = (0, 4, 7, 10)
    elif suffix.startswith("sus2"):
        intervals = (0, 2, 7, 12)
    elif suffix.startswith("sus4"):
        intervals = (0, 5, 7, 12)
    elif suffix.startswith("add9"):
        intervals = (0, 4, 7, 14)
    else:
        intervals = (0, 4, 7, 12)
    return [base + interval for interval in intervals]
