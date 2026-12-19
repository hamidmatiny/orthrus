# ORTHRUS container image (ADR-0036). Every image this build pulls is pinned by digest
# (tests/meta/test_pins.py); there is deliberately no `# syntax=` directive, which would pull a
# BuildKit frontend by tag. Re-pinning the base is a reviewed change (docs/release-checklist.md).

# Build stage: install ORTHRUS and its locked runtime dependencies into a virtual environment.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.26@sha256:3d868e555f8f1dbc324afa005066cd11e1053fc4743b9808ca8025283e65efa5 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/orthrus/.venv
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
COPY policy ./policy
COPY schemas ./schemas
RUN uv sync --locked --no-dev --no-editable --python /usr/local/bin/python3.12

# Final stage: the virtual environment only, run as a non-root user with no home directory.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
LABEL org.opencontainers.image.title="orthrus" \
      org.opencontainers.image.description="Discover, verify, log and cut off AI agents." \
      org.opencontainers.image.source="https://github.com/hamidmatiny/orthrus" \
      org.opencontainers.image.licenses="Apache-2.0"
COPY --from=build /opt/orthrus/.venv /opt/orthrus/.venv
ENV PATH=/opt/orthrus/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 65532:65532
WORKDIR /work
ENTRYPOINT ["orthrus"]
CMD ["--help"]
