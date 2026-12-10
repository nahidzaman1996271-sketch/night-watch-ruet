
FROM python:3.13-slim
WORKDIR /app
COPY app.py engine.py facts.py grammar.py rules.py schema.py ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000
USER 65534:65534
EXPOSE 8000
CMD ["python", "-B", "app.py"]
