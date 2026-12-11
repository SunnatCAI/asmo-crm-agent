FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Tashkent
WORKDIR /app
# fonts-dejavu-core: kunlik PDF hisobotda o'zbek (lotin/kirill) harflari uchun
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bot ./bot
COPY web ./web
RUN useradd -m agent && mkdir -p /data && chown agent /data
USER agent
CMD ["python", "-m", "bot.main"]
