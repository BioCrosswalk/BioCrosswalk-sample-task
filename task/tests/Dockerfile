FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258

ENV LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    TZ=UTC \
    PYTHONDONTWRITEBYTECODE=1 \
    VERIFIER_CONTAINER=separate

COPY test.sh test_outputs.py truth.json build_truth.py /tests/

RUN chown -R root:root /tests \
    && chmod 0700 /tests /tests/test.sh \
    && chmod 0600 /tests/test_outputs.py /tests/truth.json /tests/build_truth.py \
    && mkdir -p /app/output /logs/verifier \
    && printf 'separate\n' > /etc/verifier-container \
    && chmod 0444 /etc/verifier-container
