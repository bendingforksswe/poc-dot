mod clients;
mod config;
mod db;
mod ws;

use axum::{
    extract::{Path, State, WebSocketUpgrade},
    http::StatusCode,
    response::IntoResponse,
    routing::{delete, get, post, put},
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
        .route("/users", get(db_users_handler))
        .route("/users/user/:id", get(db_user_handler))
        .route("/devices", get(db_devices_handler))
        .route("/devices/device/:id", get(db_device_handler))
        .route("/homes", get(db_homes_handler))
        .route("/homes/home", post(post_home_handler))
        .route(
            "/homes/home/:id",
            get(db_home_handler)
                .put(put_home_handler)
                .delete(delete_home_handler),
        )
        .route("/rooms", get(db_rooms_handler))
        .route("/rooms/in-home/:home_id", get(db_rooms_in_home_handler))
        .route("/rooms/room", post(post_room_handler))
        .route(
            "/rooms/room/:id",
            get(db_room_handler)
                .put(put_room_handler)
                .delete(delete_room_handler),
        )
        .route("/messages", get(db_messages_handler))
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

async fn post_home_handler(
    State(state): State<AppState>,
    Json(input): Json<db::HomeInput>,
) -> impl IntoResponse {
    db::create_home(&state.db, input).await
}

async fn put_home_handler(
    State(state): State<AppState>,
    Path(id): Path<Uuid>,
    Json(input): Json<db::HomeUpdate>,
) -> impl IntoResponse {
    db::upsert_home(&state.db, id, input).await
}

async fn delete_home_handler(
    State(state): State<AppState>,
    Path(id): Path<Uuid>,
) -> impl IntoResponse {
    db::delete_home(&state.db, id).await
}

async fn db_rooms_handler(State(state): State<AppState>) -> impl IntoResponse {
    db::rooms(&state.db).await
}

async fn db_rooms_in_home_handler(
    State(state): State<AppState>,
    Path(home_id): Path<Uuid>,
) -> impl IntoResponse {
    db::rooms_in_home(&state.db, home_id).await
}

async fn db_room_handler(State(state): State<AppState>, Path(id): Path<Uuid>) -> impl IntoResponse {
    db::room(&state.db, id).await
}

async fn post_room_handler(
    State(state): State<AppState>,
    Json(input): Json<db::RoomInput>,
) -> impl IntoResponse {
    db::create_room(&state.db, input).await
}

async fn put_room_handler(
    State(state): State<AppState>,
    Path(id): Path<Uuid>,
    Json(input): Json<db::RoomUpdate>,
) -> impl IntoResponse {
    db::upsert_room(&state.db, id, input).await
}

async fn delete_room_handler(
    State(state): State<AppState>,
    Path(id): Path<Uuid>,
) -> impl IntoResponse {
    db::delete_room(&state.db, id).await
}

async fn db_messages_handler(State(state): State<AppState>) -> impl IntoResponse {
    db::messages(&state.db).await
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    info!("Shutdown signal received");
}
