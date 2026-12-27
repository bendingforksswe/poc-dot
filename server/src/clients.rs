use std::time::Duration;

use base64::{engine::general_purpose::STANDARD as BASE64, Engine as _};
use reqwest::Client;
use serde::{Deserialize, Serialize};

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

#[derive(Debug, Clone, Copy, Deserialize)]
pub struct VadStreamEvent {
    pub speech_started: bool,
    pub speech_ended: bool,
}

#[derive(Debug, Deserialize)]
pub struct SttResponse {
    pub text: String,
    #[allow(dead_code)]
    pub language: Option<String>,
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

    pub fn vad_no_speech_timeout(&self) -> Duration {
        Duration::from_millis(self.config.vad_no_speech_timeout_ms)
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

    pub async fn vad_stream_start(&self, session_id: &str) -> Result<(), String> {
        let url = format!(
            "{}/vad/stream/{session_id}/start?min_silence_ms={}",
            self.config.vad_url.trim_end_matches('/'),
            self.config.vad_silence_ms,
        );
        let resp = self
            .http
            .post(&url)
            .timeout(Duration::from_secs(5))
            .send()
            .await
            .map_err(|e| format!("VAD stream start failed: {e}"))?;

        if !resp.status().is_success() {
            return Err(format!("VAD stream start returned HTTP {}", resp.status()));
        }
        Ok(())
    }

    pub async fn vad_stream_chunk(
        &self,
        session_id: &str,
        pcm_bytes: &[u8],
    ) -> Result<VadStreamEvent, String> {
        let url = format!(
            "{}/vad/stream/{session_id}/chunk?min_silence_ms={}",
            self.config.vad_url.trim_end_matches('/'),
            self.config.vad_silence_ms,
        );
        let resp = self
            .http
            .post(&url)
            .header("Content-Type", "application/octet-stream")
            .timeout(Duration::from_secs(5))
            .body(pcm_bytes.to_vec())
            .send()
            .await
            .map_err(|e| format!("VAD stream chunk failed: {e}"))?;

        if !resp.status().is_success() {
            return Err(format!("VAD stream chunk returned HTTP {}", resp.status()));
        }

        resp.json()
            .await
            .map_err(|e| format!("Invalid VAD stream JSON: {e}"))
    }

    pub async fn vad_stream_stop(&self, session_id: &str) {
        let url = format!(
            "{}/vad/stream/{session_id}",
            self.config.vad_url.trim_end_matches('/'),
        );
        let _ = self
            .http
            .delete(&url)
            .timeout(Duration::from_secs(3))
            .send()
            .await;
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
                "Ho ricevuto il tuo messaggio che dice: {user_text}"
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
}
