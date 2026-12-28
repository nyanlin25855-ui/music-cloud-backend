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
    instrument = str(arrangement.get("instrument") or "piano").lower()
    guitar_mode = "guitar" in instrument
    band_mode = "band" in instrument
    program_name = "Acoustic Guitar (steel)" if guitar_mode else "Acoustic Grand Piano"
    main = pretty_midi.Instrument(
        program=pretty_midi.instrument_name_to_program(program_name),
        name="Guitar" if guitar_mode else "Piano",
    )

    chords = arrangement.get("chords") or ["C", "G", "Am", "F"]
    bar = max(1.0, float(arrangement.get("bar_seconds") or (240.0 / bpm)))
    beat = bar / 4.0
    t = 0.0

    for chord in chords:
        notes = chord_to_midi(chord)
        if guitar_mode:
            # Gentle down/up strums rather than one silent-sounding sustained block.
            pattern = [(0.0, 0.42, 88), (0.75, 0.22, 66), (1.0, 0.38, 78),
                       (2.0, 0.38, 82), (2.75, 0.22, 64), (3.0, 0.38, 76)]
            for beat_pos, length, velocity in pattern:
                for index, pitch in enumerate(notes):
                    start = t + beat_pos * beat + index * 0.012
                    main.notes.append(pretty_midi.Note(
                        velocity=velocity, pitch=pitch,
                        start=start, end=start + beat * length
                    ))
        else:
            # Piano chord stabs with a soft repeat on beats 3 and 4.
            for beat_pos, length, velocity in [(0.0, 1.65, 86), (2.0, 1.55, 72)]:
                for pitch in notes:
                    main.notes.append(pretty_midi.Note(
                        velocity=velocity, pitch=pitch,
                        start=t + beat_pos * beat,
                        end=t + beat_pos * beat + beat * length
                    ))
        t += bar
    pm.instruments.append(main)

    if band_mode:
        bass = pretty_midi.Instrument(
            program=pretty_midi.instrument_name_to_program("Electric Bass (finger)"),
            name="Bass",
        )
        t = 0.0
        for chord in chords:
            root = chord_to_midi(chord)[0] - 24
            for beat_pos in (0.0, 2.0):
                start = t + beat_pos * beat
                bass.notes.append(pretty_midi.Note(
                    velocity=82, pitch=max(28, root),
                    start=start, end=start + beat * 1.7
                ))
            t += bar
        pm.instruments.append(bass)

        drums = pretty_midi.Instrument(program=0, is_drum=True, name="Drum Demo")
        t = 0.0
        for _ in chords:
            for beat_pos in (0.0, 2.0):
                start = t + beat_pos * beat
                drums.notes.append(pretty_midi.Note(
                    velocity=88, pitch=36, start=start, end=start + 0.12
                ))
            for beat_pos in (1.0, 3.0):
                start = t + beat_pos * beat
                drums.notes.append(pretty_midi.Note(
                    velocity=72, pitch=38, start=start, end=start + 0.12
                ))
            t += bar
        pm.instruments.append(drums)

    pm.write(str(output))
    return output


def render_wav(midi_path: Path, output: Path) -> Path | None:
    fluidsynth = shutil.which("fluidsynth")
    soundfont = _find_soundfont()
    if not fluidsynth or not soundfont:
        return None

    command = [
        fluidsynth, "-ni", "-g", "0.9", str(soundfont),
        str(midi_path), "-F", str(output), "-r", "44100",
    ]
    subprocess.run(command, check=True, capture_output=True, text=True, timeout=180)
    if not output.exists() or output.stat().st_size <= 44:
        raise RuntimeError("FluidSynth produced an empty backing track")
    return output


def chord_to_midi(chord: str) -> list[int]:
    names = {
        "C": 60, "C#": 61, "Db": 61, "D": 62, "D#": 63, "Eb": 63,
        "E": 64, "F": 65, "F#": 66, "Gb": 66, "G": 67, "G#": 68,
        "Ab": 68, "A": 69, "A#": 70, "Bb": 70, "B": 71,
    }
    root = chord[:2] if len(chord) > 1 and chord[1] in "#b" else chord[:1]
    minor = "m" in chord[len(root):]
    base = names.get(root, 60)
    return [base, base + (3 if minor else 4), base + 7, base + 12]
