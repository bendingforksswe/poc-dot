mod clients;
mod config;
mod db;
mod ws;

use axum::{
    extract::{Path, State, WebSocketUpgrade},
    http::StatusCode,
    response::IntoResponse,
    routing::get,
    Json, Router,
};
use tower_http::trace::TraceLayer;
use tracing::info;
use tracing_subscriber::{layer::SubscriberExt, util::SubscriberInitExt, EnvFilter};
use uuid::Uuid;

use crate::{clients::ServiceClients, config::Config};
use sqlx::postgres::PgPool;

#[derive(Clone)]
struct AppState {
    clients: ServiceClients,
    db: PgPool,
}

#[tokio::main]
async fn main() {
    tracing_subscriber::registry()
        .with(EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info")))
        .with(tracing_subscriber::fmt::layer())
        .init();

    let cfg = Config::from_env();
    let bind_addr = cfg.server_addr.clone();
    let db = sqlx::postgres::PgPoolOptions::new()
        .max_connections(5)
        .connect_lazy(&cfg.db_url)
        .expect("invalid DB_URL");
    let state = AppState {
        clients: ServiceClients::new(cfg),
        db,
    };

    let app = Router::new()
        .route("/health", get(health_handler))
        .route("/ws", get(ws_handler))
        .route("/db/users", get(db_users_handler))
        .route("/db/users/user/:id", get(db_user_handler))
        .route("/db/devices", get(db_devices_handler))
        .route("/db/devices/device/:id", get(db_device_handler))
        .route("/db/homes", get(db_homes_handler))
        .route("/db/homes/home/:id", get(db_home_handler))
        .route("/db/messages", get(db_messages_handler))
        .layer(TraceLayer::new_for_http())
        .with_state(state);

    let listener = tokio::net::TcpListener::bind(&bind_addr)
        .await
        .expect("failed to bind TCP listener");
    info!("FossDot PoC server listening on {bind_addr}");

    axum::serve(listener, app)
        .with_graceful_shutdown(shutdown_signal())
        .await
        .expect("server error");
}

async fn health_handler(State(state): State<AppState>) -> impl IntoResponse {
    let report = state.clients.check_health().await;
    let status = if report.status == "ok" {
        StatusCode::OK
    } else {
        StatusCode::SERVICE_UNAVAILABLE
    };
    (status, Json(report))
}

async fn ws_handler(ws: WebSocketUpgrade, State(state): State<AppState>) -> impl IntoResponse {
    ws.on_upgrade(move |socket| ws::handle_socket(socket, state.clients))
}

async fn db_users_handler(State(state): State<AppState>) -> impl IntoResponse {
    db::users(&state.db).await
}

async fn db_user_handler(State(state): State<AppState>, Path(id): Path<Uuid>) -> impl IntoResponse {
    db::user(&state.db, id).await
}

async fn db_devices_handler(State(state): State<AppState>) -> impl IntoResponse {
    db::devices(&state.db).await
}

async fn db_device_handler(
    State(state): State<AppState>,
    Path(id): Path<Uuid>,
) -> impl IntoResponse {
    db::device(&state.db, id).await
}

async fn db_homes_handler(State(state): State<AppState>) -> impl IntoResponse {
    db::homes(&state.db).await
}

async fn db_home_handler(State(state): State<AppState>, Path(id): Path<Uuid>) -> impl IntoResponse {
    db::home(&state.db, id).await
}

async fn db_messages_handler(State(state): State<AppState>) -> impl IntoResponse {
    db::messages(&state.db).await
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    info!("Shutdown signal received");
}
