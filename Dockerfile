FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install the package (non-editable); the sources are not needed afterwards.
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install . && rm -rf src

# Default texts; config/ is usually mounted from the host (with config.json and the texts).
COPY config/texts.json ./config/texts.json

RUN useradd --uid 1000 --create-home elfy && mkdir -p data && chown elfy:elfy data
USER elfy

VOLUME ["/app/data"]

CMD ["elfy"]
