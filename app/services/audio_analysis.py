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
        
        import numpy as np
        


        sr = 11025
        
        window_seconds = 20.0
        
        duration = float(librosa.get_duration(path=str(path)))
        
        total = min(duration, 420.0)
        
        result["duration_seconds"] = round(total, 3)
        
        result["sample_rate"] = sr
        


        # Scan short windows across the complete song. This avoids the heavy

        # seven-minute STFT array that stalls small Render Free instances.

        starts = list(np.arange(0.0, max(total - window_seconds, 0.0) + 0.01, window_seconds)) or [0.0]
        
        profiles = []
        
        bpm_values = []
        
        for start in starts:
            
            y, _ = librosa.load(path, sr=sr, mono=True, offset=float(start), duration=window_seconds)
            
            if len(y) < sr * 2:
                
                continue
                
            chroma = librosa.feature.chroma_stft(y=y, sr=sr, n_fft=2048, hop_length=1024)
            
            profiles.append(chroma.mean(axis=1))
            
            if len(bpm_values) < 3 and (start == starts[0] or start >= total * 0.45):
                
                tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
                
                bpm_values.append(float(tempo[0] if hasattr(tempo, "__len__") else tempo))
                


        if profiles:
            
            profile = np.mean(np.stack(profiles), axis=0)
            
            names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
            
            major = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
            
            scores = [sum(profile[p] * major[(p-r) % 12] for p in range(12)) for r in range(12)]
            
            root = max(range(12), key=lambda i: scores[i])
            
            result["key"] = names[root]
            
            result["pitch_confidence"] = round(float(max(profile) / (sum(profile) + 1e-9)), 3)
            
        if bpm_values:
            
            result["bpm"] = round(float(np.median(bpm_values)), 1)
            
        result["engine"] = "librosa-full-song-windowed-chroma"
        
    except Exception as exc:
        
        result["warning"] = f"Audio analysis unavailable: {exc}"
        
    return result
    



















































