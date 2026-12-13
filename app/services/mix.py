from __future__ import annotations
import subprocess
from pathlib import Path
from ..config import settings

def mix_vocal_and_instrument(vocal: Path, instrument_wav: Path, output: Path) -> Path:
    cmd = [settings.ffmpeg_bin, "-y", "-i", str(vocal), "-i", str(instrument_wav), "-filter_complex", "[0:a]volume=1.0[v];[1:a]volume=0.55[m];[v][m]amix=inputs=2:duration=first:dropout_transition=2, loudnorm=I=-16:TP=-1.5:LRA=11[out]", "-map", "[out]", "-codec:a", "libmp3lame", "-b:a", "192k", str(output)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return output
