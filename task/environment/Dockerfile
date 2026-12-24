FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=UTC \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends tmux asciinema procps less file unzip bzip2 xz-utils sqlite3 poppler-utils \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-deps \
        numpy==2.2.6 \
        scipy==1.15.3 \
        pandas==2.2.3 \
        python-dateutil==2.9.0.post0 \
        pytz==2024.2 \
        tzdata==2024.2 \
        six==1.17.0 \
        statsmodels==0.14.4 \
        patsy==1.0.1 \
        packaging==24.2 \
        scikit-learn==1.6.1 \
        joblib==1.4.2 \
        threadpoolctl==3.5.0 \
        openpyxl==3.1.5 \
        et-xmlfile==2.0.0 \
        xlrd==2.0.1 \
        lxml==5.3.0 \
        python-docx==1.1.2 \
        typing-extensions==4.12.2 \
        pypdf==5.1.0 \
        pdfplumber==0.11.4 \
        pdfminer.six==20231228 \
        pypdfium2==4.30.0 \
        pillow==11.0.0 \
        charset-normalizer==3.4.0 \
        cryptography==43.0.3 \
        cffi==1.17.1 \
        pycparser==2.22 \
    && pip check \
    && python -c "import numpy, scipy, pandas, statsmodels, sklearn, openpyxl, xlrd, lxml, docx, pypdf, pdfplumber"

RUN groupadd --gid 10001 agent \
    && useradd --uid 10001 --gid agent --create-home --shell /bin/bash agent

COPY data/ /app/data/
COPY data.sha256 /tmp/data.sha256

RUN set -eu; \
    rm -f /app/data/.gitkeep; \
    (cd /app && sha256sum --check --quiet --strict /tmp/data.sha256) || { printf 'build refused, shipped data differs from data.sha256\n' >&2; exit 1; }; \
    rm -f /tmp/data.sha256; \
    [ "$(find /app/data -type f | wc -l)" -eq 85 ] || { printf 'build refused, /app/data does not hold exactly the 85 listed files\n' >&2; exit 1; }; \
    refused="$(find /app/data \( \( -type d \( -iname tests -o -iname solution -o -iname solutions -o -iname oracle \) \) -o \( -type f \( -iname 'test.sh' -o -iname 'test_*.py' -o -iname 'solve.sh' -o -iname 'solve*.py' -o -iname 'truth*' -o -iname 'reward*' -o -iname 'ctrf*' -o -iname 'verdict*' \) \) \) -print)"; \
    if [ -n "$refused" ]; then printf 'build refused, verifier or solution files in environment/data:\n%s\n' "$refused" >&2; exit 1; fi; \
    refused="$(find /app/data ! -type f ! -type d -print)"; \
    if [ -n "$refused" ]; then printf 'build refused, links or special files in environment/data:\n%s\n' "$refused" >&2; exit 1; fi; \
    refused="$(grep -rlE 'verifier-only-[0-9a-f]{16}|oracle-only-[0-9a-f]{16}' /app/data || true)"; \
    if [ -n "$refused" ]; then printf 'build refused, files carrying the verifier or oracle marker:\n%s\n' "$refused" >&2; exit 1; fi; \
    chown -R root:root /app/data; \
    find /app/data -type d -exec chmod 0755 {} +; \
    find /app/data -type f -exec chmod 0644 {} +; \
    chown root:agent /app; \
    chmod 1775 /app; \
    install -d -o root -g agent -m 0775 /app/output; \
    refused="$(find / -xdev -type d -perm -0002 ! -perm -1000 -print 2>/dev/null || true)"; \
    if [ -n "$refused" ]; then printf 'build refused, world-writable directories without the sticky bit:\n%s\n' "$refused" >&2; exit 1; fi; \
    if [ -e /tests ] || [ -e /solution ]; then printf 'build refused, /tests or /solution exists in the agent image\n' >&2; exit 1; fi

WORKDIR /app
