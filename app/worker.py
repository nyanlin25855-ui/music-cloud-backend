from celery import Celery
from app.config import settings
from app.services.pipeline import run_job

celery = Celery("music_worker", broker=settings.redis_url, backend=settings.redis_url)

@celery.task(name="music.process_job")
def process_job(job_id: str, vocal_path: str, lyrics: str, instrument: str, requested_key: str | None, style: str):
    run_job(job_id, vocal_path, lyrics, instrument, requested_key, style)
