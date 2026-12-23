FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY pitwall ./pitwall
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -e .
COPY . .
COPY --from=web /web/dist ./web/dist
RUN useradd --system pitwall
USER pitwall
ENV PITWALL_HOST=0.0.0.0
EXPOSE 8765
CMD ["python", "-m", "pitwall.api"]
