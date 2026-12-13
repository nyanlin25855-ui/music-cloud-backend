# Cloud AI Music Assistant — MVP architecture

## User flow

The Android app uploads a vocal recording and lyrics to `POST /v1/jobs`. The API stores the upload, creates a job, and returns a job ID. The app polls `GET /v1/jobs/{id}` until the job is completed, then downloads MIDI/WAV/MP3 files from the result endpoints.

## Production topology

```text
Android APK
   |
   v
API Gateway / FastAPI  ---> PostgreSQL (job metadata)
   |                         |
   +--> Object Storage       +--> Redis queue
          (audio/results)          |
                                  v
                         CPU/GPU Audio Workers
                                  |
          +-----------------------+----------------------+
          | Pitch/beat/key/chord analysis                |
          | Lyrics alignment                              |
          | MIDI arrangement                              |
          | FluidSynth + licensed guitar/piano soundfont |
          | Vocal + instrument mix                        |
          +-----------------------+----------------------+
                                  |
                                  v
                         MP3/WAV/ MIDI results
```

This starter uses local files and FastAPI background tasks so it can be run without external credentials. For production, move uploads/results to S3-compatible storage, move job metadata to PostgreSQL, and run `worker.py` with Celery/Redis. GPU workers can later host a dedicated pitch/chord model without changing the mobile API.

## Analysis contract

`audio_analysis.py` currently uses librosa when installed. It returns duration, BPM, a chroma-based key estimate, confidence, and chord tokens found in lyrics. Replace or extend it with a stronger vocal-separation and melody/chord model when production accuracy is required.

## Instrument contract

`arrangement.py` turns analysis into a chord timeline. `render.py` creates MIDI block chords. A production worker should render MIDI with FluidSynth and a properly licensed piano/guitar SoundFont. Do not bundle commercial samples without a license.

## Run locally

```bash
sudo apt-get install ffmpeg fluidsynth
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Submit a job:

```bash
curl -X POST http://127.0.0.1:8000/v1/jobs \
  -F audio=@song.wav \
  -F lyrics='[C] first line\n[G] second line' \
  -F instrument=piano \
  -F style=acoustic_ballad
```

Then poll the returned job ID:

```bash
curl http://127.0.0.1:8000/v1/jobs/<JOB_ID>
curl -OJ http://127.0.0.1:8000/v1/jobs/<JOB_ID>/files/midi
```

The starter creates MIDI immediately. WAV/MP3 require a soundfont renderer to be added to the worker. This separation is intentional: the API, job system, analysis, arrangement, rendering, and mixing can be tested independently.
