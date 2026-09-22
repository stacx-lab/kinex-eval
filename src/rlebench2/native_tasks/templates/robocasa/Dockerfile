# syntax=docker/dockerfile:1
FROM ubuntu:24.04 AS bootstrap
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv build-essential ca-certificates git ffmpeg \
    libgl1 libegl1 libglib2.0-0 libsm6 libxext6 libxrender1 libgomp1 \
    libvulkan1 libx11-6 libxi6 libxrandr2 libxcursor1 libxinerama1 \
    libasound2t64 libnss3 libdbus-1-3 \
    && rm -rf /var/lib/apt/lists/*
COPY uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy \
    PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
COPY RoboEnv/ /opt/roboenv/runtime/
RUN uv venv --python /usr/bin/python3 /opt/bootstrap && \
    uv pip install --python /opt/bootstrap/bin/python '/opt/roboenv/runtime[setup]'
WORKDIR /opt/roboenv/runtime

FROM bootstrap AS simulator
# Clone before copying assets, so Git never sees a nonempty unregistered checkout.
RUN /opt/bootstrap/bin/python -m roboenv.cli.main sources sync \
    --project /opt/roboenv/runtime --backends robocasa
# A named build context reads the persistent third_party asset tree directly.
# These are regular image files, not runtime mounts or another download.
COPY --from=robocasa-assets / /opt/roboenv/runtime/third_party/robocasa/robocasa/models/assets/
COPY asset-receipts/ /opt/roboenv/runtime/.cache/roboenv/assets/robocasa/
# Native Python/packages remain image-local; RoboEnv verifies the copied assets.
RUN /opt/bootstrap/bin/python -m roboenv.cli.main prepare robocasa \
    --project /opt/roboenv/runtime --prefix /opt/sim-env --json \
    > /opt/roboenv/preparation.json && uv cache clean
COPY export.py /opt/rlebench-export.py
RUN /opt/bootstrap/bin/python /opt/rlebench-export.py robocasa
COPY 10_nvidia.json /usr/share/glvnd/egl_vendor.d/10_nvidia.json
ENV ROBOENV_ROOT=/opt/roboenv/runtime \
    NVIDIA_DRIVER_CAPABILITIES=all MUJOCO_GL=egl \
    TMPDIR=/tmp NUMBA_CACHE_DIR=/tmp/numba MPLCONFIGDIR=/tmp/mpl XDG_CACHE_HOME=/tmp/cache \
    PATH=/opt/sim-env/bin:$PATH
CMD ["/opt/sim-env/bin/python", "-m", "roboenv_runtime.runtime.supervisor", "--help"]
