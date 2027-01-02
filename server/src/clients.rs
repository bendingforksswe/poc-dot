use std::time::Duration;

use base64::{engine::general_purpose::STANDARD as BASE64, Engine as _};
use reqwest::Client;
use serde::{Deserialize, Serialize};
use serde_json::json;

use crate::config::Config;

#[derive(Clone)]
pub struct ServiceClients {
    http: Client,
    config: Config,
}

#[derive(Debug, Serialize)]
pub struct HealthReport {
    pub status: &'static str,
    pub vad: bool,
    pub stt: bool,
    pub tts: bool,
    pub llm_mode: &'static str,
}

#[derive(Debug, Deserialize)]
pub struct VadResponse {
    pub speech_detected: bool,
    pub trimmed_pcm_base64: String,
}

#[derive(Debug, Deserialize)]
pub struct SttResponse {
    pub text: String,
    #[allow(dead_code)]
    pub language: Option<String>,
}

#[derive(Debug)]
pub enum ZitadelRegistrationError {
    EmailAlreadyInUse,
    PasswordRejected,
    Unavailable,
}

#[derive(Debug)]
pub enum ZitadelLoginError {
    InvalidCredentials,
    Unavailable,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ZitadelLoginResult {
    pub session_id: String,
    pub session_token: String,
    pub user: AuthenticatedUser,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AuthenticatedUser {
    pub subject: String,
    pub name: Option<String>,
    pub email: Option<String>,
    pub preferred_username: Option<String>,
}

#[derive(Debug, Deserialize)]
struct ZitadelUserResponse {
    #[serde(rename = "userId")]
    user_id: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct ZitadelSessionCreated {
    session_id: String,
    session_token: String,
}

#[derive(Debug, Deserialize)]
struct ZitadelSessionResponse {
    session: ZitadelSession,
}

#[derive(Debug, Deserialize)]
struct ZitadelSession {
    factors: Option<ZitadelSessionFactors>,
}

#[derive(Debug, Deserialize)]
struct ZitadelSessionFactors {
    user: Option<ZitadelUserFactor>,
    password: Option<serde_json::Value>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct ZitadelUserFactor {
    id: String,
    login_name: Option<String>,
    display_name: Option<String>,
}

#[derive(Debug, Serialize)]
struct ChatCompletionRequest<'a> {
    model: &'a str,
    messages: Vec<ChatMessage<'a>>,
}

#[derive(Debug, Serialize)]
struct ChatMessage<'a> {
    role: &'a str,
    content: &'a str,
}

#[derive(Debug, Deserialize)]
struct ChatCompletionResponse {
    choices: Vec<ChatChoice>,
}

#[derive(Debug, Deserialize)]
struct ChatChoice {
    message: ChatChoiceMessage,
}

#[derive(Debug, Deserialize)]
struct ChatChoiceMessage {
    content: String,
}

impl ServiceClients {
    pub fn new(config: Config) -> Self {
        let http = Client::builder()
            .timeout(Duration::from_secs(60))
            .build()
            .expect("failed to build HTTP client");
        Self { http, config }
    }

    pub async fn check_health(&self) -> HealthReport {
        let (vad, stt, tts) = tokio::join!(
            self.ping(&self.config.vad_url),
            self.ping(&self.config.stt_url),
            self.ping(&self.config.tts_url),
        );
        let all_ok = vad && stt && tts;
        HealthReport {
            status: if all_ok { "ok" } else { "degraded" },
            vad,
            stt,
            tts,
            llm_mode: if self.config.use_mock_llm() {
                "mock"
            } else {
                "openai_compatible"
            },
        }
    }

    async fn ping(&self, base_url: &str) -> bool {
        let url = format!("{}/health", base_url.trim_end_matches('/'));
        match self
            .http
            .get(&url)
            .timeout(Duration::from_secs(3))
            .send()
            .await
        {
            Ok(resp) => resp.status().is_success(),
            Err(_) => false,
        }
    }

    pub async fn run_vad(&self, pcm_bytes: &[u8]) -> Result<Option<Vec<u8>>, String> {
        let url = format!("{}/vad", self.config.vad_url.trim_end_matches('/'));
        let resp = self
            .http
            .post(&url)
            .header("Content-Type", "application/octet-stream")
            .body(pcm_bytes.to_vec())
            .send()
            .await
            .map_err(|e| format!("VAD request failed: {e}"))?;

        if !resp.status().is_success() {
            return Err(format!("VAD returned HTTP {}", resp.status()));
        }

        let payload: VadResponse = resp
            .json()
            .await
            .map_err(|e| format!("Invalid VAD JSON response: {e}"))?;

        if !payload.speech_detected || payload.trimmed_pcm_base64.is_empty() {
            return Ok(None);
        }

        let trimmed = BASE64
            .decode(payload.trimmed_pcm_base64)
            .map_err(|e| format!("Invalid VAD base64 audio: {e}"))?;
        Ok(Some(trimmed))
    }

    pub async fn run_stt(&self, pcm_bytes: &[u8]) -> Result<String, String> {
        let url = format!("{}/transcribe", self.config.stt_url.trim_end_matches('/'));
        let resp = self
            .http
            .post(&url)
            .header("Content-Type", "application/octet-stream")
            .body(pcm_bytes.to_vec())
            .send()
            .await
            .map_err(|e| format!("STT request failed: {e}"))?;

        if !resp.status().is_success() {
            return Err(format!("STT returned HTTP {}", resp.status()));
        }

        let payload: SttResponse = resp
            .json()
            .await
            .map_err(|e| format!("Invalid STT JSON response: {e}"))?;
        Ok(payload.text.trim().to_string())
    }

    pub async fn run_llm(&self, user_text: &str) -> Result<String, String> {
        if self.config.use_mock_llm() {
            return Ok(format!(
                "Modalità offline attiva. Ho ricevuto il tuo messaggio: {user_text}"
            ));
        }

        let url = format!(
            "{}/chat/completions",
            self.config.llm_base_url.trim_end_matches('/')
        );
        let body = ChatCompletionRequest {
            model: &self.config.llm_model,
            messages: vec![
                ChatMessage {
                    role: "system",
                    content: &self.config.llm_system_prompt,
                },
                ChatMessage {
                    role: "user",
                    content: user_text,
                },
            ],
        };

        let mut req = self.http.post(&url).json(&body);
        if !self.config.llm_api_key.is_empty() {
            req = req.bearer_auth(&self.config.llm_api_key);
        }

        let resp = req
            .send()
            .await
            .map_err(|e| format!("LLM request failed: {e}"))?;

        if !resp.status().is_success() {
            let status = resp.status();
            let err_text = resp.text().await.unwrap_or_default();
            return Err(format!("LLM returned HTTP {status}: {err_text}"));
        }

        let parsed: ChatCompletionResponse = resp
            .json()
            .await
            .map_err(|e| format!("Invalid LLM JSON response: {e}"))?;

        parsed
            .choices
            .into_iter()
            .next()
            .map(|c| c.message.content.trim().to_string())
            .filter(|s| !s.is_empty())
            .ok_or_else(|| "LLM returned an empty response".to_string())
    }

    pub async fn run_tts(&self, text: &str) -> Result<Vec<u8>, String> {
        let url = format!("{}/synthesize", self.config.tts_url.trim_end_matches('/'));
        let resp = self
            .http
            .post(&url)
            .json(&serde_json::json!({ "text": text }))
            .send()
            .await
            .map_err(|e| format!("TTS request failed: {e}"))?;

        if !resp.status().is_success() {
            return Err(format!("TTS returned HTTP {}", resp.status()));
        }

        resp.bytes()
            .await
            .map(|b| b.to_vec())
            .map_err(|e| format!("Failed reading TTS audio bytes: {e}"))
    }

    pub async fn register_zitadel_user(
        &self,
        first_name: &str,
        last_name: &str,
        email: &str,
        password: &str,
    ) -> Result<String, ZitadelRegistrationError> {
        let token = tokio::fs::read_to_string(&self.config.zitadel_admin_token_path)
            .await
            .map_err(|error| {
                tracing::error!(%error, "Unable to read Zitadel registration credentials");
                ZitadelRegistrationError::Unavailable
            })?;
        let token = token.trim();
        if token.is_empty() {
            tracing::error!("Zitadel registration credentials are empty");
            return Err(ZitadelRegistrationError::Unavailable);
        }

        let display_name = format!("{first_name} {last_name}");
        let response = self
            .http
            .post(format!(
                "{}/management/v1/users/human",
                self.config.zitadel_api_url.trim_end_matches('/')
            ))
            .header("Host", &self.config.zitadel_api_host)
            .bearer_auth(token)
            .json(&json!({
                "userName": email,
                "profile": {
                    "firstName": first_name,
                    "lastName": last_name,
                    "displayName": display_name
                },
                "email": {
                    "email": email,
                    "isEmailVerified": false
                },
                "initialPassword": password,
                "initialPasswordChangeRequired": false
            }))
            .send()
            .await
            .map_err(|error| {
                tracing::error!(%error, "Zitadel user creation request failed");
                ZitadelRegistrationError::Unavailable
            })?;

        if response.status().is_success() {
            let user: ZitadelUserResponse = response.json().await.map_err(|error| {
                tracing::error!(%error, "Invalid response from Zitadel user creation");
                ZitadelRegistrationError::Unavailable
            })?;
            if user.user_id.is_empty() {
                tracing::error!("Zitadel user creation response did not contain a user ID");
                return Err(ZitadelRegistrationError::Unavailable);
            }
            return Ok(user.user_id);
        }

        let status = response.status();
        tracing::warn!(%status, "Zitadel rejected user registration");
        match status {
            reqwest::StatusCode::CONFLICT => Err(ZitadelRegistrationError::EmailAlreadyInUse),
            reqwest::StatusCode::BAD_REQUEST | reqwest::StatusCode::UNPROCESSABLE_ENTITY => {
                Err(ZitadelRegistrationError::PasswordRejected)
            }
            _ => Err(ZitadelRegistrationError::Unavailable),
        }
    }

    pub async fn login_zitadel_user(
        &self,
        email: &str,
        password: &str,
    ) -> Result<ZitadelLoginResult, ZitadelLoginError> {
        let token = self.read_zitadel_admin_token().await?;
        let base_url = self.config.zitadel_api_url.trim_end_matches('/');
        let response = self
            .http
            .post(format!("{base_url}/v2/sessions"))
            .header("Host", &self.config.zitadel_api_host)
            .bearer_auth(&token)
            .json(&json!({
                "checks": {
                    "user": { "loginName": email },
                    "password": { "password": password }
                },
                "lifetime": "28800s"
            }))
            .send()
            .await
            .map_err(|error| {
                tracing::error!(%error, "Zitadel login request failed");
                ZitadelLoginError::Unavailable
            })?;

        if !response.status().is_success() {
            let status = response.status();
            tracing::warn!(%status, "Zitadel rejected login");
            return match status {
                reqwest::StatusCode::BAD_REQUEST
                | reqwest::StatusCode::UNAUTHORIZED
                | reqwest::StatusCode::NOT_FOUND => Err(ZitadelLoginError::InvalidCredentials),
                _ => Err(ZitadelLoginError::Unavailable),
            };
        }

        let session: ZitadelSessionCreated = response.json().await.map_err(|error| {
            tracing::error!(%error, "Invalid response from Zitadel session creation");
            ZitadelLoginError::Unavailable
        })?;
        if session.session_id.is_empty() || session.session_token.is_empty() {
            tracing::error!("Zitadel session response omitted its ID or token");
            return Err(ZitadelLoginError::Unavailable);
        }

        let response = self
            .http
            .get(format!("{base_url}/v2/sessions/{}", session.session_id))
            .header("Host", &self.config.zitadel_api_host)
            .bearer_auth(&token)
            .send()
            .await
            .map_err(|error| {
                tracing::error!(%error, "Unable to verify the created Zitadel session");
                ZitadelLoginError::Unavailable
            })?;
        if !response.status().is_success() {
            let status = response.status();
            tracing::error!(%status, "Unable to verify the created Zitadel session");
            return Err(ZitadelLoginError::Unavailable);
        }

        let details: ZitadelSessionResponse = response.json().await.map_err(|error| {
            tracing::error!(%error, "Invalid response from Zitadel session lookup");
            ZitadelLoginError::Unavailable
        })?;
        let factors = details
            .session
            .factors
            .ok_or(ZitadelLoginError::Unavailable)?;
        let user = factors.user.ok_or(ZitadelLoginError::Unavailable)?;
        if factors.password.is_none() || user.id.is_empty() {
            tracing::error!("Zitadel session is missing required authentication factors");
            return Err(ZitadelLoginError::Unavailable);
        }

        Ok(ZitadelLoginResult {
            session_id: session.session_id,
            session_token: session.session_token,
            user: AuthenticatedUser {
                subject: user.id,
                name: user.display_name,
                email: user.login_name.clone(),
                preferred_username: user.login_name,
            },
        })
    }

    pub async fn logout_zitadel_user(
        &self,
        session_id: &str,
        session_token: &str,
    ) -> Result<(), ()> {
        let response = self
            .http
            .delete(format!(
                "{}/v2/sessions/{session_id}",
                self.config.zitadel_api_url.trim_end_matches('/')
            ))
            .header("Host", &self.config.zitadel_api_host)
            .bearer_auth(session_token)
            .json(&json!({ "sessionToken": session_token }))
            .send()
            .await
            .map_err(|error| {
                tracing::error!(%error, "Zitadel logout request failed");
            })?;
        if !response.status().is_success() {
            let status = response.status();
            tracing::warn!(%status, "Zitadel rejected session termination");
            return Err(());
        }
        Ok(())
    }

    async fn read_zitadel_admin_token(&self) -> Result<String, ZitadelLoginError> {
        let token = tokio::fs::read_to_string(&self.config.zitadel_admin_token_path)
            .await
            .map_err(|error| {
                tracing::error!(%error, "Unable to read Zitadel service credentials");
                ZitadelLoginError::Unavailable
            })?;
        let token = token.trim().to_string();
        if token.is_empty() {
            tracing::error!("Zitadel service credentials are empty");
            return Err(ZitadelLoginError::Unavailable);
        }
        Ok(token)
    }
}
