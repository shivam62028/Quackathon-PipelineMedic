FROM python:3.11-slim
RUN command -v timeout && mkdir /input /wheels && chmod 755 /input /wheels \
    && touch /opt/pipelinemedic-write-probe && chmod 666 /opt/pipelinemedic-write-probe
COPY runner.py /opt/pipelinemedic/runner.py
ENV PYTHONDONTWRITEBYTECODE=1 HOME=/tmp PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1
USER 65534:65534
WORKDIR /input
ENTRYPOINT ["timeout", "--signal=KILL", "40s", "python", "-I", "/opt/pipelinemedic/runner.py"]
