//! HTTP API for the marketplace.
//!
//!   GET  /health
//!   GET  /v1/parts                         the catalog
//!   GET  /v1/parts/:id                     one part's parameters
//!   POST /v1/parts/:id/validate            body: {"teeth": 32, ...}
//!   POST /v1/parts/:id/model/:format       format: step | stl; body as above
//!
//! Missing parameters take the catalog default. A refused value comes back as
//! 422 with the sentence to show the person.

use std::collections::HashMap;
use std::sync::{Arc, Mutex};

use axum::extract::{Path, State};
use axum::http::{header, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde_json::{json, Map, Value};

use modelgen_backend::catalog::{self, Part};
use modelgen_backend::engine::{self, Model};
use modelgen_backend::error::PartError;

/// Finished models kept in memory, keyed by the resolved parameters: asking
/// for the STL after the STEP, or for a popular size again, costs nothing.
const CACHE_CAPACITY: usize = 256;

#[derive(Clone, Default)]
struct AppState {
    cache: Arc<Mutex<HashMap<String, Arc<Model>>>>,
}

struct ApiError(PartError);

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let status = match self.0 {
            PartError::UnknownPart(_) => StatusCode::NOT_FOUND,
            PartError::Invalid(_) => StatusCode::UNPROCESSABLE_ENTITY,
            PartError::Geometry(_) => StatusCode::INTERNAL_SERVER_ERROR,
        };
        (status, Json(json!({ "error": self.0.to_string() }))).into_response()
    }
}

impl From<PartError> for ApiError {
    fn from(error: PartError) -> Self {
        ApiError(error)
    }
}

async fn list_parts() -> Json<Value> {
    Json(json!({ "parts": catalog::catalog() }))
}

async fn one_part(Path(id): Path<String>) -> Result<Json<Value>, ApiError> {
    Ok(Json(json!(catalog::part_spec(&id)?)))
}

async fn validate(Path(id): Path<String>, Json(values): Json<Map<String, Value>>) -> Result<Json<Value>, ApiError> {
    let part = catalog::resolve(&id, &values)?;
    Ok(Json(json!({ "ok": true, "params": part, "figures": part.figures() })))
}

async fn model(
    State(state): State<AppState>,
    Path((id, format)): Path<(String, String)>,
    Json(values): Json<Map<String, Value>>,
) -> Result<Response, ApiError> {
    let (content_type, extension) = match format.as_str() {
        "step" => ("model/step", "step"),
        "stl" => ("model/stl", "stl"),
        other => return Err(PartError::invalid(format!("Format must be step or stl, got '{other}'")).into()),
    };

    let part = catalog::resolve(&id, &values)?;
    let model = cached_or_generate(&state, part).await?;
    let bytes = if extension == "step" { model.step.clone() } else { model.stl.clone() };

    Ok((
        [
            (header::CONTENT_TYPE, content_type.to_string()),
            (header::CONTENT_DISPOSITION, format!("attachment; filename=\"{id}.{extension}\"")),
        ],
        bytes,
    )
        .into_response())
}

async fn cached_or_generate(state: &AppState, part: Part) -> Result<Arc<Model>, PartError> {
    let key = part.cache_key();
    if let Some(model) = state.cache.lock().unwrap().get(&key) {
        return Ok(model.clone());
    }

    // The kernel is CPU-bound and blocking; keep it off the async workers.
    let model = tokio::task::spawn_blocking(move || engine::generate(&part))
        .await
        .map_err(|e| PartError::geometry(format!("The geometry kernel stopped unexpectedly: {e}")))??;
    let model = Arc::new(model);

    let mut cache = state.cache.lock().unwrap();
    if cache.len() >= CACHE_CAPACITY {
        cache.clear();
    }
    cache.insert(key, model.clone());
    Ok(model)
}

#[tokio::main]
async fn main() {
    let address = std::env::var("MODELGEN_ADDR").unwrap_or_else(|_| "127.0.0.1:8080".to_string());

    let app = Router::new()
        .route("/health", get(|| async { "ok" }))
        .route("/v1/parts", get(list_parts))
        .route("/v1/parts/:id", get(one_part))
        .route("/v1/parts/:id/validate", post(validate))
        .route("/v1/parts/:id/model/:format", post(model))
        .with_state(AppState::default());

    let listener = tokio::net::TcpListener::bind(&address).await.expect("address is free to bind");
    println!("modelgen-backend listening on http://{address}");
    axum::serve(listener, app)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await
        .expect("server runs");
}
