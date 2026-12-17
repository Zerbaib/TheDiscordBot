# Image of the bot. The database runs in its own container: see
# docker-compose.yml.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /bot

# Requirements first: this layer is rebuilt only when they change
COPY requirements.txt .
RUN pip install -r requirements.txt

# Unprivileged user. UID 1000 is the usual first user on Linux, so the
# mounted config/ folder stays writable (the bot creates emojis.json there)
RUN useradd --create-home --uid 1000 bot \
    && mkdir logs \
    && chown bot:bot logs
COPY --chown=bot:bot . .

USER bot
CMD ["python", "main.py"]
