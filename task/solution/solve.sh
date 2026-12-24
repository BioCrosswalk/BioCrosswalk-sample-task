#!/bin/bash
set -euo pipefail
export ORACLE_MARKER="oracle-only-c0cb26dc14304336"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONHASHSEED=0
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
SOLUTION_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_DIR=/app/data
OUTPUT_DIR=/app/output
mkdir -p "$OUTPUT_DIR"
python3 -I -W ignore "$SOLUTION_DIR/oracle.py" "$DATA_DIR" "$OUTPUT_DIR/answer.json"
