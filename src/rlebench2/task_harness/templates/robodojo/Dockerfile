# syntax=docker/dockerfile:1
ARG SIM_BASE=ubuntu:24.04
FROM ${SIM_BASE}
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv build-essential ca-certificates git ffmpeg zstd \
    libgl1 libegl1 libglib2.0-0 libsm6 libxext6 libxrender1 libgomp1 \
    libvulkan1 libx11-6 libxi6 libxrandr2 libxcursor1 libxinerama1 \
    libasound2t64 libnss3 libdbus-1-3 libxt6t64 libglu1-mesa \
    && rm -rf /var/lib/apt/lists/*
COPY uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy \
    PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
COPY RoboEnv/ /opt/roboenv/runtime/
RUN uv venv --python /usr/bin/python3 /opt/bootstrap && \
    uv pip install --python /opt/bootstrap/bin/python '/opt/roboenv/runtime[setup]'
WORKDIR /opt/roboenv/runtime
ARG BACKEND
ARG OMNI_KIT_ACCEPT_EULA
ARG ROBOENV_BEHAVIOR_ACCEPT_LICENSE
ENV OMNI_KIT_ACCEPT_EULA=${OMNI_KIT_ACCEPT_EULA} \
    ROBOENV_BEHAVIOR_ACCEPT_LICENSE=${ROBOENV_BEHAVIOR_ACCEPT_LICENSE} \
    ROBOENV_ASSET_CACHE=/opt/roboenv/assets
# A named build context reads the persistent RoboDojo depot directly (pinned inventory and
# REVISION/Assets). These are regular image files, not runtime mounts or another download;
# RoboEnv verifies every file against the pinned source before installation continues.
COPY --from=robodojo-assets / /opt/roboenv/assets/robodojo/
COPY install.py /opt/rlebench-install.py
COPY export.py /opt/export.py
RUN /opt/bootstrap/bin/python /opt/rlebench-install.py ${BACKEND} && uv cache clean
COPY 10_nvidia.json /usr/share/glvnd/egl_vendor.d/10_nvidia.json
COPY nvidia_icd.json /usr/share/vulkan/icd.d/nvidia_icd.json
ENV ROBOENV_ROOT=/opt/roboenv/runtime \
    NVIDIA_DRIVER_CAPABILITIES=all MUJOCO_GL=egl \
    VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json \
    VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json \
    TMPDIR=/tmp NUMBA_CACHE_DIR=/tmp/numba MPLCONFIGDIR=/tmp/mpl XDG_CACHE_HOME=/tmp/cache \
    PATH=/opt/sim-env/bin:$PATH
CMD ["/opt/sim-env/bin/python", "-m", "roboenv_runtime.runtime.supervisor", "--help"]
