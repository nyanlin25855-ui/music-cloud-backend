FROM python:3.11-slim



RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fluidsynth fluid-soundfont-gm && rm -rf /var/lib/apt/lists/*



ENV SOUNDFONT_PATH=/usr/share/sounds/sf2/FluidR3_GM.sf2



WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

COPY worker.py .

COPY .env.example .env

RUN mkdir -p /app/data/uploads /app/data/results

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

