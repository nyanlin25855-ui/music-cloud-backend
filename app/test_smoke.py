from app.services.audio_analysis import chords_from_lyrics
from app.services.arrangement import build_arrangement


def test_chords_and_arrangement():
    chords = chords_from_lyrics('[C] first line [G] second line [Am]')
    assert chords == ['C', 'G', 'Am']
    item = build_arrangement({'duration_seconds': 30, 'bpm': 80, 'chords_from_lyrics': chords}, 'piano')
    assert item['chords'] == chords
    assert item['bar_seconds'] == 10
