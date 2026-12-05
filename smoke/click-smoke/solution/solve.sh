#!/bin/bash
set -e
cd /app
printf '\n\ndef smoke_answer() -> int:\n    return 42\n' >> src/click/utils.py
