ARG PYTHON_VERSION=3.10
ARG PYTHON_DISTRO=bookworm

FROM python:${PYTHON_VERSION}-${PYTHON_DISTRO}

# Smooth logging
ENV PYTHONUNBUFFERED=1

WORKDIR /app

ENTRYPOINT [ "/bin/bash", "./docker-entrypoint.sh" ]
CMD ["main.py"]

COPY ./*.py /app/
COPY ./requirements.unix.txt /app/
COPY ./docker-entrypoint.sh /app/
COPY ./packet_processors/* /app/packet_processors/

RUN apt update && \
    apt install -y --no-install-recommends dos2unix && \
    apt clean && \
    rm -rf /var/lib/apt/lists/*
RUN dos2unix ./docker-entrypoint.sh
RUN python -m pip install --no-cache-dir -r requirements.unix.txt