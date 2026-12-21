# syntax=docker/dockerfile:1
# SentinelQA on Linux: Python + the C++ toolchain, so the same image can build/test the samples and run the CLI.
#   docker build -t sentinelqa .
#   docker run --rm sentinelqa --help
#   docker run --rm -v "$PWD/out:/reports" --entrypoint bash sentinelqa scripts/ci/run_suite.sh
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Debian 12 ships CMake 3.25 (>= 3.21, which `ctest --output-junit` needs).
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential cmake ninja-build \
 && rm -rf /var/lib/apt/lists/*

# Run as an unprivileged user; /reports is where results are written (mount a host folder there).
RUN useradd --create-home --uid 1000 sentinel \
 && mkdir /reports \
 && chown sentinel:sentinel /reports

WORKDIR /app

# Dependencies first: this layer is reused until pyproject.toml or the package sources change.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e ".[dev]"

COPY . .
RUN chown -R sentinel:sentinel /app
USER sentinel

ENV REPORTS_DIR=/reports \
    SENTINELQA_REPORTS_DIR=/reports
VOLUME ["/reports"]

ENTRYPOINT ["sentinelqa"]
CMD ["--help"]
