# Jetson Nano Dockerfile (L4T base). Adjust BASE_IMAGE to your JetPack version if needed.
ARG BASE_IMAGE=nvcr.io/nvidia/l4t-base:latest
FROM ${BASE_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive \
	PYTHONUNBUFFERED=1 \
	PIP_NO_CACHE_DIR=1

# System deps: Python3, GStreamer, gst-python, and useful plugins
RUN apt-get update && apt-get install -y --no-install-recommends \
	python3 python3-pip python3-gi python3-gi-cairo \
	gstreamer1.0-tools \
	gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
	gstreamer1.0-libav \
	gir1.2-gst-plugins-base-1.0 gir1.2-gstreamer-1.0 \
	libglib2.0-0 ca-certificates \
	&& rm -rf /var/lib/apt/lists/*

# NVIDIA accelerated plugins are provided by JetPack; GStreamer should pick up nvv4l2* elements inside the container when run with --runtime nvidia.

WORKDIR /app
COPY requirements.txt ./
RUN python3 -m pip install --upgrade pip && pip3 install -r requirements.txt

COPY . /app

# Default ports (override as needed)
#  - 14550 MAVLink
#  - 5600 video in, 5601 video out
EXPOSE 14550/udp 5600/udp 5601/udp

# Default command: run the MAVLink receiver (can override to run run_osd.py)
CMD ["python3", "main.py", "--bind-ip", "0.0.0.0", "--port", "14550"]
