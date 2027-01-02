mod clients;
mod config;
mod db;
mod ws;

use axum::{
    extract::{Path, State, WebSocketUpgrade},
    http::StatusCode,
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use serde::{Deserialize, Serialize};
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
        .route("/auth/register", post(register_handler))
        .route("/auth/login", post(login_handler))
        .route("/auth/logout", post(logout_handler))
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

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct RegistrationInput {
    first_name: String,
    last_name: String,
    email: String,
    password: String,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct RegistrationResponse {
    user_id: String,
}

#[derive(Serialize)]
struct RegistrationErrorResponse {
    error: &'static str,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct LoginInput {
    email: String,
    password: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct LogoutInput {
    session_id: String,
    session_token: String,
}

#[derive(Serialize)]
struct LoginErrorResponse {
    error: &'static str,
}

async fn login_handler(State(state): State<AppState>, Json(input): Json<LoginInput>) -> Response {
    let email = input.email.trim();
    if !valid_email(email) || input.password.is_empty() || input.password.chars().count() > 256 {
        return (
            StatusCode::BAD_REQUEST,
            Json(LoginErrorResponse {
                error: "Enter a valid email and password.",
            }),
        )
            .into_response();
    }

    match state
        .clients
        .login_zitadel_user(email, &input.password)
        .await
    {
        Ok(session) => (StatusCode::OK, Json(session)).into_response(),
        Err(clients::ZitadelLoginError::InvalidCredentials) => (
            StatusCode::UNAUTHORIZED,
            Json(LoginErrorResponse {
                error: "Invalid email or password.",
            }),
        )
            .into_response(),
        Err(clients::ZitadelLoginError::Unavailable) => (
            StatusCode::BAD_GATEWAY,
            Json(LoginErrorResponse {
                error: "Sign-in is temporarily unavailable.",
            }),
        )
            .into_response(),
    }
}

async fn logout_handler(State(state): State<AppState>, Json(input): Json<LogoutInput>) -> Response {
    if input.session_id.is_empty()
        || input.session_id.len() > 128
        || !input.session_id.bytes().all(|byte| byte.is_ascii_digit())
        || input.session_token.is_empty()
        || input.session_token.len() > 1024
    {
        return StatusCode::BAD_REQUEST.into_response();
    }

    match state
        .clients
        .logout_zitadel_user(&input.session_id, &input.session_token)
        .await
    {
        Ok(()) => StatusCode::NO_CONTENT.into_response(),
        Err(()) => StatusCode::BAD_GATEWAY.into_response(),
    }
}

async fn register_handler(
    State(state): State<AppState>,
    Json(input): Json<RegistrationInput>,
) -> Response {
    let first_name = input.first_name.trim();
    let last_name = input.last_name.trim();
    let email = input.email.trim();

    if first_name.is_empty()
        || first_name.chars().count() > 100
        || last_name.is_empty()
        || last_name.chars().count() > 100
        || !valid_email(email)
        || input.password.chars().count() < 8
        || input.password.chars().count() > 256
    {
        return (
            StatusCode::BAD_REQUEST,
            Json(RegistrationErrorResponse {
                error: "Enter valid names and email, and a password of at least 8 characters.",
            }),
        )
            .into_response();
    }

    match state
        .clients
        .register_zitadel_user(first_name, last_name, email, &input.password)
        .await
    {
        Ok(user_id) => {
            (StatusCode::CREATED, Json(RegistrationResponse { user_id })).into_response()
        }
        Err(clients::ZitadelRegistrationError::EmailAlreadyInUse) => (
            StatusCode::CONFLICT,
            Json(RegistrationErrorResponse {
                error: "An account with this email already exists.",
            }),
        )
            .into_response(),
        Err(clients::ZitadelRegistrationError::PasswordRejected) => (
            StatusCode::BAD_REQUEST,
            Json(RegistrationErrorResponse {
                error: "The password does not meet Zitadel's password policy.",
            }),
        )
            .into_response(),
        Err(clients::ZitadelRegistrationError::Unavailable) => (
            StatusCode::BAD_GATEWAY,
            Json(RegistrationErrorResponse {
                error: "Account registration is temporarily unavailable.",
            }),
        )
            .into_response(),
    }
}

fn valid_email(email: &str) -> bool {
    if email.len() > 254 || email.chars().any(char::is_whitespace) {
        return false;
    }

    let mut parts = email.split('@');
    let local = parts.next().unwrap_or_default();
    let domain = parts.next().unwrap_or_default();
    !local.is_empty()
        && !domain.is_empty()
        && !domain.starts_with('.')
        && !domain.ends_with('.')
        && domain.contains('.')
        && parts.next().is_none()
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

#[cfg(test)]
mod tests {
    use super::valid_email;

    #[test]
    fn accepts_basic_email_addresses() {
        assert!(valid_email("person@example.com"));
    }

    #[test]
    fn rejects_malformed_email_addresses() {
        assert!(!valid_email("person"));
        assert!(!valid_email("@example.com"));
        assert!(!valid_email("person@example"));
        assert!(!valid_email("person@exa mple.com"));
        assert!(!valid_email("person@example.com@other.com"));
    }
}
