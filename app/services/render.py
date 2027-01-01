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
    band_mode = False  # User requested a single guitar accompaniment only
    program_name = "Acoustic Guitar (steel)" if guitar_mode else "Acoustic Grand Piano"
    main = pretty_midi.Instrument(
        program=pretty_midi.instrument_name_to_program(program_name),
        name="Guitar" if guitar_mode else "Piano",
    )

    chords = arrangement.get("chords") or ["C", "G", "Am", "F"]
    bar = max(1.0, float(arrangement.get("bar_seconds") or (240.0 / bpm)))
    beat = bar / 4.0
    t = 0.0

    sections = arrangement.get("section_by_bar") or []
    for bar_index, chord in enumerate(chords):
        section = sections[bar_index] if bar_index < len(sections) else "verse"
        velocity_scale = {
            "intro": 0.68, "verse": 0.82, "pre_chorus": 0.94,
            "chorus": 1.0, "bridge": 0.78, "outro": 0.62,
        }.get(section, 0.82)
        notes = chord_to_midi(chord)
        rotation = (bar_index // 2) % min(3, len(notes))
        voicing = notes[rotation:] + [n + 12 for n in notes[:rotation]]
        if guitar_mode:
            # Adapt the one-guitar accompaniment to each inferred song section.
            if section in ("intro", "outro"):
                pattern, step_beats, base_velocity = [0, 1, 2, 1], 1.0, 48
            elif section == "bridge":
                pattern, step_beats, base_velocity = [0, 2, 1, 2, 0, 1, 2, 1], 0.5, 57
            elif section == "verse":
                pattern, step_beats, base_velocity = [0, 1, 2, 1, 0, 1, 2, 1], 0.5, 55
            elif section == "pre_chorus":
                pattern, step_beats, base_velocity = [0, 1, 2, 1, 0, 1, 2, 1], 0.5, 65
            else:
                pattern, step_beats, base_velocity = [0, 1, 2, 1, 0, 1, 2, 1], 0.5, 76

            for step, tone_index in enumerate(pattern):
                beat_pos = step * step_beats
                pitch = voicing[tone_index % len(voicing)]
                velocity = int((base_velocity + (9 if step % 4 == 0 else 0)) * velocity_scale)
                start = t + beat_pos * beat
                main.notes.append(pretty_midi.Note(
                    velocity=max(1, min(120, velocity)), pitch=pitch,
                    start=start, end=start + beat * (0.72 if step_beats >= 1 else 0.38)
                ))

            if section in ("pre_chorus", "chorus"):
                for beat_pos in (0.0, 2.0):
                    start = t + beat_pos * beat
                    for index, pitch in enumerate(voicing):
                        main.notes.append(pretty_midi.Note(
                            velocity=int((48 if section == "pre_chorus" else 58) * velocity_scale),
                            pitch=pitch, start=start + index * 0.009,
                            end=start + beat * 0.30
                        ))
        else:
            root = notes[0] - 12
            for beat_pos in (0.0, 2.0):
                start = t + beat_pos * beat
                main.notes.append(pretty_midi.Note(
                    velocity=int((78 if beat_pos == 0 else 68) * velocity_scale),
                    pitch=max(36, root if beat_pos == 0 else root + 12),
                    start=start, end=start + beat * 0.88
                ))
            for pitch in voicing:
                main.notes.append(pretty_midi.Note(
                    velocity=int(42 * velocity_scale), pitch=pitch,
                    start=t, end=t + bar * 0.92
                ))
            pattern = [0, 1, 2, 1, 0, 1, 2, 1]
            if bar_index % 4 == 3:
                pattern = [0, 2, 1, 2, 0, 1, 2, 1]
            for step, tone_index in enumerate(pattern):
                beat_pos = step * 0.5
                pitch = voicing[tone_index % len(voicing)]
                velocity = int((76 if step in (0, 4) else 59 if step % 2 else 67) * velocity_scale)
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
        for bar_index, chord in enumerate(chords):
            section = sections[bar_index] if bar_index < len(sections) else "verse"
            tones = chord_to_midi(chord)
            root = tones[0] - 24
            fifth = tones[2] - 24 if len(tones) > 2 else root + 7
            if section in ("intro", "outro", "bridge"):
                positions = (0.0, 2.0)
                pitches = (root, fifth)
                bass_scale = 0.68
            elif section == "verse":
                positions = (0.0, 2.0)
                pitches = (root, fifth)
                bass_scale = 0.82
            else:
                positions = (0.0, 1.0, 2.0, 3.0)
                pitches = (root, root, fifth, root + 12)
                bass_scale = 1.0
            for beat_pos, pitch in zip(positions, pitches):
                start = t + beat_pos * beat
                bass.notes.append(pretty_midi.Note(
                    velocity=int((80 if beat_pos in (0.0, 2.0) else 67) * bass_scale),
                    pitch=max(28, pitch), start=start,
                    end=start + beat * 0.78
                ))
            t += bar
        pm.instruments.append(bass)

        drums = pretty_midi.Instrument(program=0, is_drum=True, name="Drums")
        t = 0.0
        for bar_index, _ in enumerate(chords):
            section = sections[bar_index] if bar_index < len(sections) else "verse"
            drum_scale = 0.58 if section in ("intro", "outro") else 0.78 if section in ("verse", "bridge") else 1.0
            kick_positions = (0.0,) if section == "intro" else (0.0, 2.0)
            for beat_pos in kick_positions:
                start = t + beat_pos * beat
                drums.notes.append(pretty_midi.Note(
                    velocity=int((84 if beat_pos == 0 else 72) * drum_scale),
                    pitch=36, start=start, end=start + 0.12
                ))
            if section not in ("intro", "outro"):
                for beat_pos in (1.0, 3.0):
                    start = t + beat_pos * beat
                    drums.notes.append(pretty_midi.Note(
                        velocity=int(68 * drum_scale), pitch=38, start=start, end=start + 0.12
                    ))
                for step in range(8):
                    start = t + step * 0.5 * beat
                    drums.notes.append(pretty_midi.Note(
                        velocity=int((42 if step % 2 else 50) * drum_scale),
                        pitch=42, start=start, end=start + 0.07
                    ))
            if section in ("pre_chorus", "chorus") and bar_index % 4 == 3:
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
