FROM node:24-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt
COPY backend /app/backend
COPY ml/saved_models /app/ml/saved_models
COPY ml/register_delay.py /app/ml/register_delay.py
COPY --from=frontend /build/dist /app/frontend/dist
COPY render/start.sh /app/start.sh
ENV PYTHONPATH=/app/backend
WORKDIR /app/backend
CMD ["sh", "/app/start.sh"]
