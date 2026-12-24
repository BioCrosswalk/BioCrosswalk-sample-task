#!/usr/bin/env bash
set -euo pipefail
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONHASHSEED=0
python3 -I -W ignore "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/alt1.py" /app/data /app/output/answer.json
