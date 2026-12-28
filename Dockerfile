FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py .
COPY stevebot stevebot

# Save files live here
VOLUME /app/data

CMD ["python", "-u", "bot.py"]
