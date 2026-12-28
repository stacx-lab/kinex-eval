ARG NODE_VERSION
FROM node:${NODE_VERSION}-bookworm-slim AS kinex-build


FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv python3-numpy python3-scipy python3-yaml python3-pil \
    python3-opencv python3-msgpack ca-certificates curl git ffmpeg util-linux procps fd-find ripgrep \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv --system-site-packages /opt/agent-python \
    && userdel -r ubuntu \
    && useradd --create-home --uid 1000 agent \
    && mkdir -p /workspace/tools /workspace/skills /workspace/memos \
    && chown -R agent:agent /workspace
COPY bin/ /usr/local/bin/
COPY --from=kinex-build /usr/local/bin/node /usr/local/bin/node
ENV PATH=/opt/kinex/bin:/opt/agent-python/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON=/opt/agent-python/bin/python
WORKDIR /workspace
CMD ["sleep", "infinity"]
# Append to the shared agent image when preparing Kinex's ROS environment.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /workspace/.kinex && printf '%s\n' '{"python":{"provider":"ros-jazzy"}}' > /workspace/.kinex/kinex.json
