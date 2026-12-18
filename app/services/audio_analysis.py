from __future__ import annotations



import re

from pathlib import Path



CHORD_RE = re.compile(r"(?<![A-Za-z])([A-G](?:#|b)?(?:m|min|maj|7|m7|sus2|sus4|add9)?)(?![A-Za-z])")





def chords_from_lyrics(lyrics: str) -> list[str]:
    
    found: list[str] = []
    
    for chord in CHORD_RE.findall(lyrics or ""):
        
        if chord not in found:
            
            found.append(chord)
            
    return found
    




def analyze_audio(path: Path, lyrics: str = "") -> dict:
    
    result = {
        
        "duration_seconds": 0.0,
        
        "sample_rate": None,
        
        "bpm": None,
        
        "key": None,
        
        "pitch_confidence": None,
        
        "chords_from_lyrics": chords_from_lyrics(lyrics),
        
        "engine": "metadata-only",
        
    }
    
    try:
        
        import librosa
        


        # Analyse the complete song up to the API's 7-minute upload limit.

        # 11.025 kHz is enough for vocal key/BPM estimation and keeps Render

        # Free memory/CPU usage manageable.

        y, sr = librosa.load(path, sr=11025, mono=True, duration=420.0)
        
        result["duration_seconds"] = round(float(librosa.get_duration(y=y, sr=sr)), 3)
        
        result["sample_rate"] = int(sr)
        
        # Beat tracking on the first minute is a stable, fast BPM estimate;

        # chroma below still uses the complete uploaded song for global key.

        tempo_y = y[: min(len(y), sr * 60)]
        
        tempo, _ = librosa.beat.beat_track(y=tempo_y, sr=sr)
        
        result["bpm"] = round(float(tempo[0] if hasattr(tempo, "__len__") else tempo), 1)
        
        # STFT chroma is much faster than chroma_cqt and uses the complete song.

        chroma = librosa.feature.chroma_stft(y=y, sr=sr, n_fft=2048, hop_length=512)
        
        profile = chroma.mean(axis=1)
        
        names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
        
        major = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
        
        scores = [sum(profile[p] * major[(p-r) % 12] for p in range(12)) for r in range(12)]
        
        root = max(range(12), key=lambda i: scores[i])
        
        result["key"] = names[root]
        
        result["pitch_confidence"] = round(float(max(profile) / (sum(profile) + 1e-9)), 3)
        
        result["engine"] = "librosa-full-song-chroma"
        
    except Exception as exc:
        
        result["warning"] = f"Audio analysis unavailable: {exc}"
        
    return result
    




































