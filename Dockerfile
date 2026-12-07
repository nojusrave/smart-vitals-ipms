# One image for all three services; docker-compose.yml picks the command.
FROM python:3.13-slim
WORKDIR /srv
COPY requirements-services.txt .
RUN pip install --no-cache-dir -r requirements-services.txt
COPY app/ app/
COPY src/ src/
COPY dashboard/ dashboard/
COPY simulator/iot_simulator.py simulator/
COPY models/ models/
COPY data/demo_vitals.csv data/
