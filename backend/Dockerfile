FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    blender ffmpeg fonts-dejavu-core libgl1-mesa-dri libegl1 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py security_core.py safety_pipeline.py firemotion_router.py firemotion_story.py firemotion_local.py firemotion_jobs.py firemotion_prompts.py model_connector.py model_routes.json usage_store.py media_generation.py motion_generation.py .

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
