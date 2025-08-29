## Telemetry Jetson (MAVLink + Video OSD)

### Overview
- `main.py`: MAVLink UDP receiver (logs and prints messages)
- `run_osd.py`: Receives video via RTP/H264, overlays MAVLink HUD text, forwards enhanced stream
- Dockerized for Jetson Nano (L4T). Configure ports and IPs as needed.

### Build (on Jetson Nano)
1) Ensure NVIDIA container runtime is enabled.
2) Build:
```bash
docker build -t telemetry-jetson:latest .
```

### Run MAVLink receiver
```bash
docker run --rm -it \
  --network host \
  --runtime nvidia \
  -v $PWD/logs:/app/logs \
  telemetry-jetson:latest \
  python3 main.py --bind-ip 0.0.0.0 --port 14550 --csv logs/telemetry.csv
```

### Run video OSD pipeline
- Assumes video in at UDP/5600 and forwards to ground at `<GROUND_IP>:5601`.
- Use `--use-nv` on Jetson for HW decode/encode.
```bash
docker run --rm -it \
  --network host \
  --runtime nvidia \
  telemetry-jetson:latest \
  python3 run_osd.py \
    --mav-bind-ip 0.0.0.0 --mav-port 14550 \
    --in-port 5600 \
    --out-host <GROUND_IP> --out-port 5601 \
    --bitrate 6000000 \
    --use-nv
```

### Notes
- If `nvv4l2decoder/enc` are unavailable, omit `--use-nv` to use CPU (`avdec_h264`/`x264enc`).
- Tune bitrate and `iframeinterval/key-int-max` for link quality.
- Only visuals are overlaid; no control commands emitted.

### GHCR (GitHub Container Registry)
- After pushing to `main` or creating a tag, the workflow builds and publishes an arm64 image at `ghcr.io/<owner>/<repo>:<tag>`.
- Authenticate and pull on Jetson:
```bash
# Login (optional; public images may not need this)
echo $GITHUB_TOKEN | docker login ghcr.io -u <OWNER> --password-stdin

# Pull latest from main (by SHA or branch tag)
docker pull ghcr.io/<OWNER>/<REPO>:main

# Run OSD using published image
docker run --rm -it --network host --runtime nvidia ghcr.io/<OWNER>/<REPO>:main \
  python3 run_osd.py --mav-bind-ip 0.0.0.0 --mav-port 14550 \
  --in-port 5600 --out-host <GROUND_IP> --out-port 5601 --bitrate 6000000 --use-nv
```

- Replace `<OWNER>` and `<REPO>` with your GitHub org/user and repository names.
