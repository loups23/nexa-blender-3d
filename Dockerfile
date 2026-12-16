FROM nvidia/cuda:12.2.2-runtime-ubuntu22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget xz-utils python3 python3-pip libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libxkbcommon0 libsm6 libice6 libegl1 \
    && rm -rf /var/lib/apt/lists/*
RUN wget -q https://download.blender.org/release/Blender4.2/blender-4.2.3-linux-x64.tar.xz \
    && tar -xf blender-4.2.3-linux-x64.tar.xz -C /opt && rm blender-4.2.3-linux-x64.tar.xz \
    && ln -s /opt/blender-4.2.3-linux-x64/blender /usr/local/bin/blender
RUN pip3 install --no-cache-dir runpod
COPY handler.py /handler.py
CMD ["python3", "-u", "/handler.py"]