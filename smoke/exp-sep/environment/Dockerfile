FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 TZ=UTC LC_ALL=C.UTF-8 LANG=C.UTF-8 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates less && rm -rf /var/lib/apt/lists/*
ARG REPO_URL=https://github.com/pallets/click.git
ARG BASE_COMMIT=cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
RUN git init -q /app && cd /app && git remote add origin "$REPO_URL" \
 && git fetch -q --depth 1 origin "$BASE_COMMIT" && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "$BASE_COMMIT"
WORKDIR /app
COPY constraints.txt /opt/ctf/constraints.txt
ENV PIP_CONSTRAINT=/opt/ctf/constraints.txt
RUN pip install --no-cache-dir -c /opt/ctf/constraints.txt -e . pytest==8.4.1
