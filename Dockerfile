FROM python:3.12-slim
RUN useradd --uid 10077 tara
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -q -r requirements.txt
COPY db db
COPY web web
COPY tara tara
ARG VERSION=dev
ENV TARA_VERSION=$VERSION PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER tara
CMD ["python", "-m", "tara", "run"]
