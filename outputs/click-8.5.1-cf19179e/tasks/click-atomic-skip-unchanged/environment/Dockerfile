FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 TZ=UTC LC_ALL=C.UTF-8 LANG=C.UTF-8 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates less && rm -rf /var/lib/apt/lists/*
ARG REPO_URL=https://github.com/pallets/click.git
ARG BASE_COMMIT=cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
RUN git init -q /app && cd /app && git remote add origin "$REPO_URL" \
 && git fetch -q --depth 1 origin "$BASE_COMMIT" && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "$BASE_COMMIT"
WORKDIR /app
COPY constraints.txt /opt/tf/constraints.txt
ENV PIP_CONSTRAINT=/opt/tf/constraints.txt
RUN pip install --no-cache-dir -c /opt/tf/constraints.txt -e . pytest==8.4.1
