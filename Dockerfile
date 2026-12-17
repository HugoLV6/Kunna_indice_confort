# Node.js es el servidor HTTP; Python se utiliza como motor de datos y ML.
FROM node:22-bookworm-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# Python 3.11 de Debian Bookworm, con un entorno aislado para scikit-learn.
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv \
    && python3 -m venv /opt/venv \
    && rm -rf /var/lib/apt/lists/*
ENV PATH="/opt/venv/bin:$PATH"

COPY package*.json ./
RUN npm install --omit=dev --no-audit --no-fund
COPY modelo/requirements.txt ./modelo/requirements.txt
RUN pip install --no-cache-dir -r modelo/requirements.txt

COPY server.js ./
COPY src ./src
COPY views ./views
COPY modelo ./modelo
CMD ["node", "/app/server.js"]
