ARG SIM_IMAGE
FROM ${SIM_IMAGE}
COPY wheels/ /opt/benchmark-wheels/
RUN uv pip install --no-cache --python /opt/sim-env/bin/python --no-deps --reinstall /opt/benchmark-wheels/roboenv-*.whl \
    && if ls /opt/benchmark-wheels/roboenv_runtime-*.whl >/dev/null 2>&1; then uv pip install --no-cache --python /opt/sim-env/bin/python --no-deps --reinstall /opt/benchmark-wheels/roboenv_runtime-*.whl; fi \
    && uv pip install --no-cache --python /opt/bootstrap/bin/python --no-deps --reinstall /opt/benchmark-wheels/*.whl \
    && rm -rf /opt/benchmark-wheels
COPY harness/ /opt/benchmark-harness/harness/
ENV PYTHONPATH=/opt/benchmark-harness
