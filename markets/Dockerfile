# Image légère pour le service « marchés » : pas de torch, Kokoro, ffmpeg ni spaCy (inutiles ici)
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=America/New_York

RUN apt-get update \
 && apt-get install -y --no-install-recommends tzdata ca-certificates libcairo2 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN pip install "requests[socks]>=2.31" "Pillow>=10.0" "python-dotenv>=1.0" numpy cairosvg

COPY . .

RUN useradd -u 1000 -m shorts \
 && mkdir -p /app/output /app/state /app/cache \
 && chown -R shorts:shorts /app
USER shorts

CMD ["python", "-m", "markets.scheduler"]
