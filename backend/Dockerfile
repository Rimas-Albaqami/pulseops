# One image, two jobs: the API (default command) and the worker (python -m app.worker).
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
# The code runs as a user without root rights, so it must be readable whatever permissions
# the files had on the host.
RUN chmod -R a+rX /app && useradd --create-home appuser
USER appuser
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
