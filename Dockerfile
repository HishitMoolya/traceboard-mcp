FROM python:3.12-slim
WORKDIR /service
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml README.md ./
COPY traceboard ./traceboard
RUN pip install --no-cache-dir .
USER 10001:10001
EXPOSE 8000
CMD ["traceboard", "--http", "--host", "0.0.0.0"]
