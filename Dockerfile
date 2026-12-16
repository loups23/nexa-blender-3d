FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends git build-essential ffmpeg libgl1 libglib2.0-0 libgomp1 libportaudio2 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/nexa
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
RUN git clone https://github.com/antgroup/ditto-talkinghead /opt/ditto && git -C /opt/ditto checkout c3e47eee2e626500017a0556b470d6d4182f85e8 && rm -rf /opt/ditto/.git && git clone https://github.com/TMElyralab/MuseTalk /opt/musetalk && git -C /opt/musetalk checkout c7513c27150a86d8c11222a5058940269fd06196 && rm -rf /opt/musetalk/.git
COPY weights.py .
RUN python weights.py
COPY *.py ./
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_NUM_THREADS=2 PYTHONPATH=/opt/ditto:/opt/musetalk
RUN python -m compileall -q . && python -c "import photo, video, controls, playout, server; from livekit.plugins import elevenlabs, groq, silero; silero.VAD.load()"
EXPOSE 8011
CMD ["python", "server.py"]