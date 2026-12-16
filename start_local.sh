#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -f .env ]; then cp config.example .env; chmod 600 .env; echo 'Renseigne les clés privées dans .env puis relance.'; exit 1; fi
docker build -t nexa22-livekit .
exec docker run --rm --gpus all --env-file .env -e NEXA_RUN_MODE=pc -p 127.0.0.1:8011:8011 nexa22-livekit