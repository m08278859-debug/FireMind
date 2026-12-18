FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    blender ffmpeg fonts-dejavu-core libgl1-mesa-dri libegl1 \
    build-essential ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sprongmotion_runner.c .
ARG SPRONGMOTION_RUNTIME_COMMIT=e11fe9ae04cefdf964345670eea0427e4d0049a3
RUN set -eux; \
    mkdir -p /tmp/sprongmotion-runtime /usr/share/licenses/sprongmotion-runtime; \
    curl -fsSL "https://github.com/SegerEnd/sprongmotion-runtime/archive/${SPRONGMOTION_RUNTIME_COMMIT}.tar.gz" -o /tmp/sprongmotion-runtime.tar.gz; \
    tar -xzf /tmp/sprongmotion-runtime.tar.gz --strip-components=1 -C /tmp/sprongmotion-runtime; \
    make -C /tmp/sprongmotion-runtime lib; \
    cc -std=c11 -O2 -Wall -Wextra -Werror \
      -I/tmp/sprongmotion-runtime/include \
      sprongmotion_runner.c /tmp/sprongmotion-runtime/build/libsprongmotion.a \
      -pthread -lm -o /usr/local/bin/sprongmotion-runner; \
    chmod 0755 /usr/local/bin/sprongmotion-runner; \
    cp /tmp/sprongmotion-runtime/LICENSE /tmp/sprongmotion-runtime/NOTICE /usr/share/licenses/sprongmotion-runtime/; \
    mkdir -p /usr/share/licenses/sprongmotion-model; \
    curl -fsSL "https://huggingface.co/SegerEnd/SprongMotion-14M/resolve/f1c84bf/LICENSE" -o /usr/share/licenses/sprongmotion-model/LICENSE; \
    curl -fsSL "https://huggingface.co/SegerEnd/SprongMotion-14M/resolve/f1c84bf/NOTICE" -o /usr/share/licenses/sprongmotion-model/NOTICE; \
    rm -rf /tmp/sprongmotion-runtime /tmp/sprongmotion-runtime.tar.gz
COPY main.py security_core.py safety_pipeline.py firemotion_router.py firemotion_story.py firemotion_local.py firemotion_jobs.py firemotion_prompts.py sprongmotion.py model_connector.py model_routes.json usage_store.py media_generation.py motion_generation.py .

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
