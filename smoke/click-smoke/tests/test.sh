#!/bin/bash
cd /app
cp /tests/test_feature.py tests/test_feature_smoke.py
if pytest -q tests/test_feature_smoke.py tests/test_basic.py -p no:cacheprovider; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
