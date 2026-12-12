# Build: docker build -t modelgen-backend backend
# Run:   docker run -p 8080:8080 modelgen-backend
#
# The first build compiles OpenCascade from source and takes a long time;
# after that Docker's layer cache keeps it.

FROM rust:1-bookworm AS toolchain
RUN apt-get update \
    && apt-get install -y --no-install-recommends cmake \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app

FROM toolchain AS build
# Dependencies first, so editing src/ does not rebuild OpenCascade.
COPY Cargo.toml Cargo.lock* ./
RUN mkdir src && echo "fn main() {}" > src/main.rs && cargo build --release && rm -rf src
COPY src ./src
RUN touch src/main.rs && cargo build --release

FROM debian:bookworm-slim
COPY --from=build /app/target/release/modelgen-backend /usr/local/bin/modelgen-backend
ENV MODELGEN_ADDR=0.0.0.0:8080
EXPOSE 8080
CMD ["modelgen-backend"]
