use axum::extract::ws::{Message, WebSocket};
use serde::{Deserialize, Serialize};
use tracing::{debug, error, info, warn};

use crate::clients::ServiceClients;

// 16 kHz * 2 bytes/sample * 30 seconds max per utterance in PoC
const MAX_AUDIO_BUFFER_BYTES: usize = 16_000 * 2 * 30;

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum ClientMessage {
    StartListening,
    EndOfSpeech,
    Cancel,
    Ping,
}

#[derive(Debug, Serialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum ServerMessage {
    Status { state: &'static str },
    Transcript { text: String },
    LlmResponse { text: String },
    AudioStart { format: &'static str },
    AudioEnd,
    NoSpeech,
    Error { message: String },
    Pong,
}

async fn send_json(socket: &mut WebSocket, msg: &ServerMessage) -> bool {
    match serde_json::to_string(msg) {
        Ok(json) => socket.send(Message::Text(json)).await.is_ok(),
        Err(err) => {
            error!("Failed to serialize WebSocket message: {err}");
            false
        }
    }
}

pub async fn handle_socket(mut socket: WebSocket, clients: ServiceClients) {
    info!("WebSocket client connected");
    let mut audio_buffer: Vec<u8> = Vec::new();
    let _ = send_json(&mut socket, &ServerMessage::Status { state: "idle" }).await;

    while let Some(Ok(frame)) = socket.recv().await {
        match frame {
            Message::Binary(chunk) => {
                if audio_buffer.len() + chunk.len() > MAX_AUDIO_BUFFER_BYTES {
                    warn!("Audio buffer limit reached; truncating incoming audio");
                    continue;
                }
                audio_buffer.extend_from_slice(&chunk);
            }
            Message::Text(raw_text) => {
                let parsed: Result<ClientMessage, _> = serde_json::from_str(&raw_text);
                match parsed {
                    Ok(ClientMessage::Ping) => {
                        if !send_json(&mut socket, &ServerMessage::Pong).await {
                            break;
                        }
                    }
                    Ok(ClientMessage::StartListening) => {
                        audio_buffer.clear();
                        if !send_json(&mut socket, &ServerMessage::Status { state: "listening" })
                            .await
                        {
                            break;
                        }
                    }
                    Ok(ClientMessage::Cancel) => {
                        audio_buffer.clear();
                        if !send_json(&mut socket, &ServerMessage::Status { state: "idle" }).await {
                            break;
                        }
                    }
                    Ok(ClientMessage::EndOfSpeech) => {
                        let utterance = std::mem::take(&mut audio_buffer);
                        if !process_utterance(&mut socket, &clients, &utterance).await {
                            break;
                        }
                    }
                    Err(err) => {
                        let _ = send_json(
                            &mut socket,
                            &ServerMessage::Error {
                                message: format!("Invalid control message: {err}"),
                            },
                        )
                        .await;
                    }
                }
            }
            Message::Close(_) => {
                info!("WebSocket client closed connection");
                break;
            }
            Message::Ping(_) | Message::Pong(_) => {}
        }
    }

    info!("WebSocket client disconnected");
}

async fn process_utterance(
    socket: &mut WebSocket,
    clients: &ServiceClients,
    utterance: &[u8],
) -> bool {
    if utterance.is_empty() {
        return send_json(socket, &ServerMessage::NoSpeech).await
            && send_json(socket, &ServerMessage::Status { state: "idle" }).await;
    }

    if !send_json(
        socket,
        &ServerMessage::Status {
            state: "processing",
        },
    )
    .await
    {
        return false;
    }

    debug!("Running VAD on {} PCM bytes", utterance.len());
    let trimmed_pcm = match clients.run_vad(utterance).await {
        Ok(Some(pcm)) => pcm,
        Ok(None) => {
            return send_json(socket, &ServerMessage::NoSpeech).await
                && send_json(socket, &ServerMessage::Status { state: "idle" }).await;
        }
        Err(err) => return send_pipeline_error(socket, err).await,
    };

    debug!("Running STT on {} trimmed PCM bytes", trimmed_pcm.len());
    let transcript = match clients.run_stt(&trimmed_pcm).await {
        Ok(text) if !text.is_empty() => text,
        Ok(_) => {
            return send_json(socket, &ServerMessage::NoSpeech).await
                && send_json(socket, &ServerMessage::Status { state: "idle" }).await;
        }
        Err(err) => return send_pipeline_error(socket, err).await,
    };

    if !send_json(
        socket,
        &ServerMessage::Transcript {
            text: transcript.clone(),
        },
    )
    .await
    {
        return false;
    }

    debug!("Calling LLM for transcript: {transcript}");
    let reply_text = match clients.run_llm(&transcript).await {
        Ok(text) => text,
        Err(err) => return send_pipeline_error(socket, err).await,
    };

    if !send_json(
        socket,
        &ServerMessage::LlmResponse {
            text: reply_text.clone(),
        },
    )
    .await
    {
        return false;
    }

    debug!("Running TTS on LLM reply");
    let wav_audio = match clients.run_tts(&reply_text).await {
        Ok(bytes) => bytes,
        Err(err) => return send_pipeline_error(socket, err).await,
    };

    send_json(socket, &ServerMessage::Status { state: "speaking" }).await
        && send_json(socket, &ServerMessage::AudioStart { format: "wav" }).await
        && socket.send(Message::Binary(wav_audio)).await.is_ok()
        && send_json(socket, &ServerMessage::AudioEnd).await
        && send_json(socket, &ServerMessage::Status { state: "idle" }).await
}

async fn send_pipeline_error(socket: &mut WebSocket, message: String) -> bool {
    error!("Pipeline error: {message}");
    send_json(socket, &ServerMessage::Error { message }).await
        && send_json(socket, &ServerMessage::Status { state: "idle" }).await
}
