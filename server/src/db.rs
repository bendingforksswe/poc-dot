use axum::{http::StatusCode, response::IntoResponse, Json};
use chrono::{DateTime, Utc};
use serde::Serialize;
use serde_json::Value;
use sqlx::postgres::PgPool;
use sqlx::types::Json as SqlxJson;
use uuid::Uuid;

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct User {
    pub id: Uuid,
    pub email: String,
    pub display_name: String,
    pub idp_issuer: String,
    pub idp_subject: String,
    pub created_at: DateTime<Utc>,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct UserContext {
    pub user_id: Uuid,
    pub markdown_content: String,
    pub updated_at: DateTime<Utc>,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct McpServer {
    pub id: Uuid,
    pub user_id: Uuid,
    pub name: String,
    pub transport: String,
    pub config: SqlxJson<Value>,
    pub enabled: bool,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct Skill {
    pub id: Uuid,
    pub user_id: Uuid,
    pub name: String,
    pub trigger_phrase: Option<String>,
    pub definition: SqlxJson<Value>,
    pub enabled: bool,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct Home {
    pub id: Uuid,
    pub owner_id: Uuid,
    pub name: String,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct Room {
    pub id: Uuid,
    pub home_id: Uuid,
    pub name: String,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct Device {
    pub id: Uuid,
    pub user_id: Uuid,
    pub room_id: Option<Uuid>,
    pub name: String,
    pub llm_config: SqlxJson<Value>,
    pub created_at: DateTime<Utc>,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct ConversationMessage {
    pub id: i64,
    pub device_id: Uuid,
    pub user_id: Option<Uuid>,
    pub role: String,
    pub content: String,
    pub metadata: SqlxJson<Value>,
    pub created_at: DateTime<Utc>,
}

pub async fn users(pool: &PgPool) -> impl IntoResponse {
    let result = sqlx::query_as::<_, User>(
        "SELECT id, email, display_name, idp_issuer, idp_subject, created_at FROM users",
    )
    .fetch_all(pool)
    .await;
    typed_query_response(result)
}

pub async fn user(pool: &PgPool, id: Uuid) -> impl IntoResponse {
    let result = sqlx::query_as::<_, User>(
        "SELECT id, email, display_name, idp_issuer, idp_subject, created_at FROM users WHERE id = $1",
    )
    .bind(id)
    .fetch_optional(pool)
    .await;
    typed_optional_query_response(result)
}

pub async fn devices(pool: &PgPool) -> impl IntoResponse {
    let result = sqlx::query_as::<_, Device>(
        "SELECT id, user_id, room_id, name, llm_config, created_at FROM devices",
    )
    .fetch_all(pool)
    .await;
    typed_query_response(result)
}

pub async fn device(pool: &PgPool, id: Uuid) -> impl IntoResponse {
    let result = sqlx::query_as::<_, Device>(
        "SELECT id, user_id, room_id, name, llm_config, created_at FROM devices WHERE id = $1",
    )
    .bind(id)
    .fetch_optional(pool)
    .await;
    typed_optional_query_response(result)
}

pub async fn homes(pool: &PgPool) -> impl IntoResponse {
    let result = sqlx::query_as::<_, Home>("SELECT id, owner_id, name FROM homes")
        .fetch_all(pool)
        .await;
    typed_query_response(result)
}

pub async fn home(pool: &PgPool, id: Uuid) -> impl IntoResponse {
    let result = sqlx::query_as::<_, Home>("SELECT id, owner_id, name FROM homes WHERE id = $1")
        .bind(id)
        .fetch_optional(pool)
        .await;
    typed_optional_query_response(result)
}

pub async fn messages(pool: &PgPool) -> impl IntoResponse {
    let result = sqlx::query_as::<_, ConversationMessage>(
        "SELECT id, device_id, user_id, role, content, metadata, created_at FROM conversation_messages",
    )
    .fetch_all(pool)
    .await;
    typed_query_response(result)
}
fn typed_query_response<T: Serialize>(
    result: Result<Vec<T>, sqlx::Error>,
) -> axum::response::Response {
    match result {
        Ok(rows) => (StatusCode::OK, Json(rows)).into_response(),
        Err(error) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(serde_json::json!({ "error": error.to_string() })),
        )
            .into_response(),
    }
}

fn typed_optional_query_response<T: Serialize>(
    result: Result<Option<T>, sqlx::Error>,
) -> axum::response::Response {
    match result {
        Ok(Some(row)) => (StatusCode::OK, Json(row)).into_response(),
        Ok(None) => (
            StatusCode::NOT_FOUND,
            Json(serde_json::json!({ "error": "not found" })),
        )
            .into_response(),
        Err(error) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(serde_json::json!({ "error": error.to_string() })),
        )
            .into_response(),
    }
}
