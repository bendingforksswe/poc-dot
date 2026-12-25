use axum::{http::StatusCode, response::IntoResponse, Json};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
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

#[allow(dead_code)] // non ancora usata nel PoC
#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct UserContext {
    pub user_id: Uuid,
    pub markdown_content: String,
    pub updated_at: DateTime<Utc>,
}

#[allow(dead_code)] // non ancora usata nel PoC
#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct McpServer {
    pub id: Uuid,
    pub user_id: Uuid,
    pub name: String,
    pub transport: String,
    pub config: SqlxJson<Value>,
    pub enabled: bool,
}

#[allow(dead_code)] // non ancora usata nel PoC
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

#[derive(Debug, Deserialize)]
pub struct HomeInput {
    pub owner_id: Uuid,
    pub name: String,
}

#[derive(Debug, Deserialize)]
pub struct HomeUpdate {
    pub owner_id: Option<Uuid>,
    pub name: Option<String>,
}

#[derive(Debug, Serialize, sqlx::FromRow)]
pub struct Room {
    pub id: Uuid,
    pub home_id: Uuid,
    pub name: String,
}

#[derive(Debug, Deserialize)]
pub struct RoomInput {
    pub home_id: Uuid,
    pub name: String,
}

#[derive(Debug, Deserialize)]
pub struct RoomUpdate {
    pub home_id: Option<Uuid>,
    pub name: Option<String>,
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

pub async fn create_home(pool: &PgPool, input: HomeInput) -> impl IntoResponse {
    let id = Uuid::new_v4();
    let result = sqlx::query_as::<_, Home>(
        "INSERT INTO homes (id, owner_id, name) VALUES ($1, $2, $3)
         RETURNING id, owner_id, name",
    )
    .bind(id)
    .bind(input.owner_id)
    .bind(input.name)
    .fetch_one(pool)
    .await;

    match result {
        Ok(home) => (StatusCode::CREATED, Json(home)).into_response(),
        Err(error) => mutation_error_response(error),
    }
}

pub async fn upsert_home(pool: &PgPool, id: Uuid, input: HomeUpdate) -> impl IntoResponse {
    let existing = sqlx::query_as::<_, Home>("SELECT id, owner_id, name FROM homes WHERE id = $1")
        .bind(id)
        .fetch_optional(pool)
        .await;

    let existing = match existing {
        Ok(home) => home,
        Err(error) => return mutation_error_response(error),
    };
    let status = if existing.is_some() {
        StatusCode::OK
    } else {
        StatusCode::CREATED
    };

    let (owner_id, name) = match existing {
        Some(home) => (
            input.owner_id.unwrap_or(home.owner_id),
            input.name.unwrap_or(home.name),
        ),
        None => match (input.owner_id, input.name) {
            (Some(owner_id), Some(name)) => (owner_id, name),
            _ => {
                return (
                    StatusCode::BAD_REQUEST,
                    Json(
                        serde_json::json!({ "error": "owner_id and name are required to create a home" }),
                    ),
                )
                    .into_response()
            }
        },
    };

    let result = sqlx::query_as::<_, Home>(
        "INSERT INTO homes (id, owner_id, name) VALUES ($1, $2, $3)
         ON CONFLICT (id) DO UPDATE
         SET owner_id = EXCLUDED.owner_id, name = EXCLUDED.name
         RETURNING id, owner_id, name",
    )
    .bind(id)
    .bind(owner_id)
    .bind(name)
    .fetch_one(pool)
    .await;

    match result {
        Ok(home) => (status, Json(home)).into_response(),
        Err(error) => mutation_error_response(error),
    }
}

pub async fn delete_home(pool: &PgPool, id: Uuid) -> impl IntoResponse {
    let result = sqlx::query("DELETE FROM homes WHERE id = $1")
        .bind(id)
        .execute(pool)
        .await;

    match result {
        Ok(result) if result.rows_affected() > 0 => StatusCode::NO_CONTENT.into_response(),
        Ok(_) => (
            StatusCode::NOT_FOUND,
            Json(serde_json::json!({ "error": "not found" })),
        )
            .into_response(),
        Err(error) => mutation_error_response(error),
    }
}

pub async fn rooms(pool: &PgPool) -> impl IntoResponse {
    let result = sqlx::query_as::<_, Room>("SELECT id, home_id, name FROM rooms")
        .fetch_all(pool)
        .await;
    typed_query_response(result)
}

pub async fn rooms_in_home(pool: &PgPool, home_id: Uuid) -> impl IntoResponse {
    let result =
        sqlx::query_as::<_, Room>("SELECT id, home_id, name FROM rooms WHERE home_id = $1")
            .bind(home_id)
            .fetch_all(pool)
            .await;
    typed_query_response(result)
}

pub async fn room(pool: &PgPool, id: Uuid) -> impl IntoResponse {
    let result = sqlx::query_as::<_, Room>("SELECT id, home_id, name FROM rooms WHERE id = $1")
        .bind(id)
        .fetch_optional(pool)
        .await;
    typed_optional_query_response(result)
}

pub async fn create_room(pool: &PgPool, input: RoomInput) -> impl IntoResponse {
    let id = Uuid::new_v4();
    let result = sqlx::query_as::<_, Room>(
        "INSERT INTO rooms (id, home_id, name) VALUES ($1, $2, $3)
         RETURNING id, home_id, name",
    )
    .bind(id)
    .bind(input.home_id)
    .bind(input.name)
    .fetch_one(pool)
    .await;

    match result {
        Ok(room) => (StatusCode::CREATED, Json(room)).into_response(),
        Err(error) => mutation_error_response(error),
    }
}

pub async fn upsert_room(pool: &PgPool, id: Uuid, input: RoomUpdate) -> impl IntoResponse {
    let existing = sqlx::query_as::<_, Room>("SELECT id, home_id, name FROM rooms WHERE id = $1")
        .bind(id)
        .fetch_optional(pool)
        .await;

    let existing = match existing {
        Ok(room) => room,
        Err(error) => return mutation_error_response(error),
    };
    let status = if existing.is_some() {
        StatusCode::OK
    } else {
        StatusCode::CREATED
    };

    let (home_id, name) = match existing {
        Some(room) => (
            input.home_id.unwrap_or(room.home_id),
            input.name.unwrap_or(room.name),
        ),
        None => match (input.home_id, input.name) {
            (Some(home_id), Some(name)) => (home_id, name),
            _ => {
                return (
                    StatusCode::BAD_REQUEST,
                    Json(
                        serde_json::json!({ "error": "home_id and name are required to create a room" }),
                    ),
                )
                    .into_response()
            }
        },
    };

    let result = sqlx::query_as::<_, Room>(
        "INSERT INTO rooms (id, home_id, name) VALUES ($1, $2, $3)
         ON CONFLICT (id) DO UPDATE
         SET home_id = EXCLUDED.home_id, name = EXCLUDED.name
         RETURNING id, home_id, name",
    )
    .bind(id)
    .bind(home_id)
    .bind(name)
    .fetch_one(pool)
    .await;

    match result {
        Ok(room) => (status, Json(room)).into_response(),
        Err(error) => mutation_error_response(error),
    }
}

pub async fn delete_room(pool: &PgPool, id: Uuid) -> impl IntoResponse {
    let result = sqlx::query("DELETE FROM rooms WHERE id = $1")
        .bind(id)
        .execute(pool)
        .await;

    match result {
        Ok(result) if result.rows_affected() > 0 => StatusCode::NO_CONTENT.into_response(),
        Ok(_) => (
            StatusCode::NOT_FOUND,
            Json(serde_json::json!({ "error": "not found" })),
        )
            .into_response(),
        Err(error) => mutation_error_response(error),
    }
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

fn mutation_error_response(error: sqlx::Error) -> axum::response::Response {
    if let sqlx::Error::Database(database_error) = &error {
        match database_error.code().as_deref() {
            Some("23505") => (
                StatusCode::CONFLICT,
                Json(serde_json::json!({ "error": "resource already exists" })),
            )
                .into_response(),
            Some("23503") => (
                StatusCode::BAD_REQUEST,
                Json(serde_json::json!({ "error": "referenced record does not exist" })),
            )
                .into_response(),
            _ => (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(serde_json::json!({ "error": error.to_string() })),
            )
                .into_response(),
        }
    } else {
        (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(serde_json::json!({ "error": error.to_string() })),
        )
            .into_response()
    }
}
