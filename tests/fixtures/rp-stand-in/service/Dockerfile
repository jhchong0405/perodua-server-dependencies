FROM python:3.12-alpine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: 'psycopg[binary]>=3.2,<4'
WORKDIR /srv
COPY rp /srv/rp
RUN chmod -R a+rX /srv/rp
USER 10001
