# من جذر المشروع: docker build -f bot/Dockerfile -t mamdouh-bot .
FROM python:3.13-slim
WORKDIR /app
COPY bot/requirements.txt bot/requirements.txt
RUN pip install --no-cache-dir -r bot/requirements.txt
COPY gold_price_scraper.py .
COPY bot bot
ENV DB_PATH=/data/bot.db
VOLUME /data
EXPOSE 8000
# عملية واحدة بس، لأن الردود شغالة جواها
CMD ["uvicorn", "bot.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
