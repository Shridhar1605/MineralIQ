FROM node:22-slim AS web
WORKDIR /web
ARG VITE_ASSISTANT_GPU=false
ARG VITE_ASSISTANT_CPU=false
ARG VITE_ASSISTANT_NCM_EXPERIMENT=false
ENV VITE_ASSISTANT_GPU=${VITE_ASSISTANT_GPU} VITE_ASSISTANT_CPU=${VITE_ASSISTANT_CPU} VITE_ASSISTANT_NCM_EXPERIMENT=${VITE_ASSISTANT_NCM_EXPERIMENT}
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils postgresql-client curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /srv/requirements.txt
RUN pip install --no-cache-dir -r /srv/requirements.txt
COPY backend/app /srv/backend/app
COPY fixtures /srv/fixtures
COPY taxonomy /srv/taxonomy
COPY scripts /srv/scripts
COPY db /srv/db
COPY docs/ai_review_rubric.json /srv/docs/ai_review_rubric.json
COPY --from=web /web/dist /srv/frontend/dist
RUN mkdir -p /srv/data
ENV PYTHONPATH=/srv/backend/app
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
