FROM python:3.13-slim

# libzbar0 lets pyzbar read QR codes; OpenCV's decoder is the fallback without it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libzbar0 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY omr ./omr
COPY bench ./bench
COPY Frontend ./Frontend

ENV SNAPGRADE_STORAGE_DIR=/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
