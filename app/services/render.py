from __future__ import annotations
from pathlib import Path
import shutil
import subprocess
from .arrangement import build_arrangement
from ..config import settings

def render_midi(arrangement: dict, output: Path) -> Path:
    import pretty_midi
    pm = pretty_midi.PrettyMIDI(initial_tempo=float(arrangement["bpm"]))
    program = pretty_midi.instrument_name_to_program("Acoustic Guitar (steel)") if "guitar" in arrangement["instrument"].lower() else pretty_midi.instrument_name_to_program("Acoustic Grand Piano")
    inst = pretty_midi.Instrument(program=program, name=arrangement["instrument"])
    t = 0.0
    bar = float(arrangement["bar_seconds"])
    for chord in arrangement["chords"]:
        notes = chord_to_midi(chord)
        for midi_note in notes:
            inst.notes.append(pretty_midi.Note(velocity=76, pitch=midi_note, start=t, end=t + bar * 0.94))
        t += bar
    pm.instruments.append(inst)
    pm.write(str(output))
    return output

def render_wav(midi_path: Path, output: Path) -> Path | None:
    if not settings.soundfont_path or not Path(settings.soundfont_path).exists():
        return None
    if not shutil.which("fluidsynth"):
        return None
    subprocess.run(["fluidsynth", "-ni", settings.soundfont_path, str(midi_path), "-F", str(output), "-r", "44100"], check=True, capture_output=True, text=True)
    return output

def chord_to_midi(chord: str) -> list[int]:
    names = {"C": 60, "C#": 61, "Db": 61, "D": 62, "D#": 63, "Eb": 63, "E": 64, "F": 65, "F#": 66, "Gb": 66, "G": 67, "G#": 68, "Ab": 68, "A": 69, "A#": 70, "Bb": 70, "B": 71}
    root = chord[:2] if len(chord) > 1 and chord[1] in "#b" else chord[:1]
    minor = "m" in chord[len(root):]
    r = names.get(root, 60)
    return [r, r + (3 if minor else 4), r + 7, r + 12]
