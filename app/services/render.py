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
    band_mode = True  # Always render a complete backing band, not piano/guitar alone
    program_name = "Acoustic Guitar (steel)" if guitar_mode else "Acoustic Grand Piano"
    main = pretty_midi.Instrument(
        program=pretty_midi.instrument_name_to_program(program_name),
        name="Guitar" if guitar_mode else "Piano",
    )

    chords = arrangement.get("chords") or ["C", "G", "Am", "F"]
    bar = max(1.0, float(arrangement.get("bar_seconds") or (240.0 / bpm)))
    beat = bar / 4.0
    t = 0.0

    for bar_index, chord in enumerate(chords):
        notes = chord_to_midi(chord)
        rotation = (bar_index // 2) % min(3, len(notes))
        voicing = notes[rotation:] + [n + 12 for n in notes[:rotation]]
        if guitar_mode:
            for step in range(8):
                beat_pos = step * 0.5
                downstroke = step % 2 == 0
                velocity = 88 if step in (0, 4) else 72 if downstroke else 59
                direction = voicing if downstroke else list(reversed(voicing))
                for index, pitch in enumerate(direction):
                    start = t + beat_pos * beat + index * 0.012
                    main.notes.append(pretty_midi.Note(
                        velocity=velocity, pitch=pitch,
                        start=start, end=start + beat * (0.34 if downstroke else 0.27)
                    ))
            main.notes.append(pretty_midi.Note(
                velocity=74, pitch=max(40, notes[0] - 12),
                start=t, end=t + beat * 1.5
            ))
        else:
            root = notes[0] - 12
            for beat_pos in (0.0, 2.0):
                start = t + beat_pos * beat
                main.notes.append(pretty_midi.Note(
                    velocity=78 if beat_pos == 0 else 68,
                    pitch=max(36, root if beat_pos == 0 else root + 12),
                    start=start, end=start + beat * 0.88
                ))
            for pitch in voicing:
                main.notes.append(pretty_midi.Note(
                    velocity=42, pitch=pitch,
                    start=t, end=t + bar * 0.92
                ))
            pattern = [0, 1, 2, 1, 0, 1, 2, 1]
            if bar_index % 4 == 3:
                pattern = [0, 2, 1, 2, 0, 1, 2, 1]
            for step, tone_index in enumerate(pattern):
                beat_pos = step * 0.5
                pitch = voicing[tone_index % len(voicing)]
                velocity = 76 if step in (0, 4) else 59 if step % 2 else 67
                start = t + beat_pos * beat
                main.notes.append(pretty_midi.Note(
                    velocity=velocity, pitch=pitch,
                    start=start, end=start + beat * 0.40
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
            tones = chord_to_midi(chord)
            root = tones[0] - 24
            fifth = tones[2] - 24 if len(tones) > 2 else root + 7
            for beat_pos, pitch in zip((0.0, 1.0, 2.0, 3.0), (root, root, fifth, root + 12)):
                start = t + beat_pos * beat
                bass.notes.append(pretty_midi.Note(
                    velocity=80 if beat_pos in (0.0, 2.0) else 67,
                    pitch=max(28, pitch), start=start,
                    end=start + beat * 0.78
                ))
            t += bar
        pm.instruments.append(bass)

        drums = pretty_midi.Instrument(program=0, is_drum=True, name="Drums")
        t = 0.0
        for bar_index, _ in enumerate(chords):
            for beat_pos in (0.0, 2.0):
                start = t + beat_pos * beat
                drums.notes.append(pretty_midi.Note(
                    velocity=84 if beat_pos == 0 else 72,
                    pitch=36, start=start, end=start + 0.12
                ))
            for beat_pos in (1.0, 3.0):
                start = t + beat_pos * beat
                drums.notes.append(pretty_midi.Note(
                    velocity=68, pitch=38, start=start, end=start + 0.12
                ))
            for step in range(8):
                start = t + step * 0.5 * beat
                drums.notes.append(pretty_midi.Note(
                    velocity=42 if step % 2 else 50,
                    pitch=42, start=start, end=start + 0.07
                ))
            if bar_index % 4 == 3:
                for step, pitch in enumerate((38, 38, 45, 47)):
                    start = t + (3.0 + step * 0.25) * beat
                    drums.notes.append(pretty_midi.Note(
                        velocity=55 + step * 5, pitch=pitch,
                        start=start, end=start + 0.10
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
    """Convert common pop chord symbols into correctly spelled MIDI chord tones."""
    names = {
        "C": 60, "C#": 61, "Db": 61, "D": 62, "D#": 63, "Eb": 63,
        "E": 64, "F": 65, "F#": 66, "Gb": 66, "G": 67, "G#": 68,
        "Ab": 68, "A": 69, "A#": 70, "Bb": 70, "B": 71,
    }
    symbol = str(chord or "C").strip()
    root = symbol[:2] if len(symbol) > 1 and symbol[1] in "#b" else symbol[:1]
    suffix = symbol[len(root):].lower()
    base = names.get(root, 60)

    # Test maj7 before minor: the letter "m" in "maj7" does not mean minor.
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
