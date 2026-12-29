use std::env;

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum LlmMode {
    Auto,
    OpenAi,
    Mock,
}

impl LlmMode {
    fn from_env(value: &str) -> Self {
        match value.trim().to_lowercase().as_str() {
            "openai" => Self::OpenAi,
            "mock" => Self::Mock,
            _ => Self::Auto,
        }
    }
}

#[derive(Clone, Debug)]
pub struct Config {
    pub server_addr: String,
    pub db_url: String,
    pub vad_url: String,
    pub stt_url: String,
    pub tts_url: String,
    pub zitadel_api_url: String,
    pub zitadel_api_host: String,
    pub zitadel_admin_token_path: String,
    pub llm_mode: LlmMode,
    pub llm_base_url: String,
    pub llm_api_key: String,
    pub llm_model: String,
    pub llm_system_prompt: String,
}

impl Config {
    /// Load configuration from environment variables.
    /// Defaults point to `127.0.0.1` so `cargo run` works directly against Compose ports.
    pub fn from_env() -> Self {
        Self {
            server_addr: env_or("SERVER_ADDR", "0.0.0.0:8080"),
            db_url: env_or(
                "DB_URL",
                "postgres://fossdot:fossdot@127.0.0.1:5432/fossdot",
            ),
            vad_url: env_or("VAD_URL", "http://127.0.0.1:8001"),
            stt_url: env_or("STT_URL", "http://127.0.0.1:8002"),
            tts_url: env_or("TTS_URL", "http://127.0.0.1:8003"),
            zitadel_api_url: env_or("ZITADEL_API_URL", "http://127.0.0.1:8082"),
            zitadel_api_host: env_or("ZITADEL_API_HOST", "localhost:8082"),
            zitadel_admin_token_path: env_or("ZITADEL_ADMIN_TOKEN_PATH", "zitadel/admin.pat"),
            llm_mode: LlmMode::from_env(&env_or("LLM_MODE", "auto")),
            llm_base_url: env_or("LLM_BASE_URL", "https://api.openai.com/v1"),
            llm_api_key: env::var("LLM_API_KEY")
                .unwrap_or_default()
                .trim()
                .to_string(),
            llm_model: env_or("LLM_MODEL", "gpt-4o-mini"),
            llm_system_prompt: env_or(
                "LLM_SYSTEM_PROMPT",
                "Sei FossDot, un assistente vocale domestico conciso e utile in italiano.",
            ),
        }
    }

    /// Resolve whether to use the external OpenAI-compatible endpoint or offline mock mode.
    pub fn use_mock_llm(&self) -> bool {
        match self.llm_mode {
            LlmMode::Mock => true,
            LlmMode::OpenAi => false,
            LlmMode::Auto => self.llm_api_key.is_empty(),
        }
    }
}

fn env_or(key: &str, default: &str) -> String {
    env::var(key)
        .ok()
        .map(|v| v.trim().to_string())
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| default.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn auto_mode_uses_mock_when_key_empty() {
        let cfg = Config {
            server_addr: "0.0.0.0:8080".into(),
            db_url: "postgres://fossdot:fossdot@127.0.0.1:5432/fossdot".into(),
            vad_url: "http://vad:8001".into(),
            stt_url: "http://stt:8002".into(),
            tts_url: "http://tts:8003".into(),
            zitadel_api_url: "http://zitadel:8080".into(),
            zitadel_api_host: "localhost:8082".into(),
            zitadel_admin_token_path: "/var/lib/zitadel/admin.pat".into(),
            llm_mode: LlmMode::Auto,
            llm_base_url: "https://api.openai.com/v1".into(),
            llm_api_key: String::new(),
            llm_model: "gpt-4o-mini".into(),
            llm_system_prompt: "test".into(),
        };
        assert!(cfg.use_mock_llm());
    }

    #[test]
    fn openai_mode_never_uses_mock() {
        let cfg = Config {
            server_addr: "0.0.0.0:8080".into(),
            db_url: "postgres://fossdot:fossdot@127.0.0.1:5432/fossdot".into(),
            vad_url: "http://vad:8001".into(),
            stt_url: "http://stt:8002".into(),
            tts_url: "http://tts:8003".into(),
            zitadel_api_url: "http://zitadel:8080".into(),
            zitadel_api_host: "localhost:8082".into(),
            zitadel_admin_token_path: "/var/lib/zitadel/admin.pat".into(),
            llm_mode: LlmMode::OpenAi,
            llm_base_url: "http://ollama:11434/v1".into(),
            llm_api_key: String::new(),
            llm_model: "llama3.2:3b".into(),
            llm_system_prompt: "test".into(),
        };
        assert!(!cfg.use_mock_llm());
    }
}
