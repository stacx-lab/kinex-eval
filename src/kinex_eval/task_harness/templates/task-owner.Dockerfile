ARG SIM_IMAGE
FROM ${SIM_IMAGE}
COPY wheels/ /opt/benchmark-wheels/
RUN uv pip install --no-cache --python /opt/bootstrap/bin/python --no-deps --reinstall /opt/benchmark-wheels/*.whl \
    && rm -rf /opt/benchmark-wheels
