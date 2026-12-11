FROM python:3.12-slim

WORKDIR /api

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY api ./api
COPY entrypoint.sh /usr/local/bin/cyberlab-api
# retire d'éventuelles fins de ligne Windows (dépôt cloné sous Windows)
RUN sed -i 's/\r$//' /usr/local/bin/cyberlab-api && chmod 755 /usr/local/bin/cyberlab-api

RUN useradd --system --no-create-home cyberlab
USER cyberlab

EXPOSE 8000

# génère SECRET_KEY si besoin, lance init-db puis gunicorn (voir entrypoint.sh)
CMD ["cyberlab-api"]
