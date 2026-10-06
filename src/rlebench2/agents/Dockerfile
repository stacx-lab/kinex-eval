ARG NODE_VERSION
FROM node:${NODE_VERSION}-bookworm-slim AS kinex-build
COPY kinex/ /opt/kinex/
WORKDIR /opt/kinex
RUN npm ci --no-audit --no-fund && npm run build

FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-venv python3-numpy python3-scipy python3-yaml python3-pil \
    python3-opencv ca-certificates curl git ffmpeg util-linux procps fd-find ripgrep \
    && rm -rf /var/lib/apt/lists/*
COPY wheels/ /opt/wheels/
RUN python3 -m venv --system-site-packages /opt/agent-python \
    && /opt/agent-python/bin/pip install --no-deps /opt/wheels/*.whl \
    && chmod -R go-rwx /opt/agent-python/lib/python*/site-packages/rlebench2/native_tasks \
    && rm -rf /opt/wheels \
    && userdel -r ubuntu \
    && useradd --create-home --uid 1000 agent \
    && mkdir -p /workspace/tools /workspace/skills /workspace/memos \
    && chown -R agent:agent /workspace
COPY bin/ /usr/local/bin/
COPY --from=kinex-build /usr/local/bin/node /usr/local/bin/node
COPY --from=kinex-build /opt/kinex/ /opt/kinex/
RUN ln -s /opt/kinex/bin/kinex.mjs /opt/kinex/bin/kinex \
    && /opt/kinex/bin/kinex --help >/dev/null
ENV PATH=/opt/kinex/bin:/opt/agent-python/bin:$PATH \
    ROBOENV_ENDPOINT=http://sim:8123 PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON=/opt/agent-python/bin/python
WORKDIR /workspace
CMD ["sleep", "infinity"]
