use axum::extract::ws::{Message, WebSocket};
use serde::{Deserialize, Serialize};
use tokio::{sync::mpsc, task::JoinHandle, time::Instant};
use tracing::{debug, error, info, warn};
use uuid::Uuid;

use crate::clients::ServiceClients;

// 16 kHz * 2 bytes/sample * 30 seconds max per utterance in PoC
const MAX_AUDIO_BUFFER_BYTES: usize = 16_000 * 2 * 30;
// 3 Silero VAD windows (3 * 512 samples * 2 bytes = 96 ms) per streaming HTTP check
const VAD_STREAM_BATCH_BYTES: usize = 512 * 2 * 3;

#[derive(Debug, Deserialize, PartialEq, Eq)]
#[serde(tag = "type", rename_all = "snake_case")]
enum ClientMessage {
    StartListening,
    EndOfSpeech,
    Cancel,
    Ping,
}

#[derive(Debug, Serialize, PartialEq, Eq)]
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

enum PipelineOutput {
    Json(ServerMessage),
    Binary(Vec<u8>),
    Finished,
}

struct ListeningSession {
    vad_session_id: String,
    audio_buffer: Vec<u8>,
    vad_batch: Vec<u8>,
    speech_started: bool,
    no_speech_deadline: Instant,
}

struct RunningPipeline {
    rx: mpsc::UnboundedReceiver<PipelineOutput>,
    handle: JoinHandle<()>,
}

enum SessionState {
    Idle,
    Listening(ListeningSession),
    Processing(RunningPipeline),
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

async fn cleanup_state(state: &mut SessionState, clients: &ServiceClients) {
    match std::mem::replace(state, SessionState::Idle) {
        SessionState::Idle => {}
        SessionState::Listening(sess) => {
            let clients = clients.clone();
            tokio::spawn(async move {
                clients.vad_stream_stop(&sess.vad_session_id).await;
            });
        }
        SessionState::Processing(pipe) => {
            pipe.handle.abort();
        }
    }
}

async fn begin_listening(
    socket: &mut WebSocket,
    state: &mut SessionState,
    clients: &ServiceClients,
) -> bool {
    cleanup_state(state, clients).await;
    let vad_session_id = Uuid::new_v4().to_string();
    if let Err(err) = clients.vad_stream_start(&vad_session_id).await {
        warn!("Could not initialize streaming VAD session (falling back to batch VAD): {err}");
    }

    if !send_json(socket, &ServerMessage::Status { state: "listening" }).await {
        clients.vad_stream_stop(&vad_session_id).await;
        return false;
    }

    *state = SessionState::Listening(ListeningSession {
        vad_session_id,
        audio_buffer: Vec::new(),
        vad_batch: Vec::new(),
        speech_started: false,
        no_speech_deadline: Instant::now() + clients.vad_no_speech_timeout(),
    });
    true
}

async fn transition_to_processing(
    socket: &mut WebSocket,
    state: &mut SessionState,
    clients: &ServiceClients,
    utterance: Vec<u8>,
) -> bool {
    cleanup_state(state, clients).await;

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

    let (tx, rx) = mpsc::unbounded_channel();
    let clients_clone = clients.clone();
    let handle = tokio::spawn(async move {
        run_utterance_pipeline(clients_clone, utterance, tx).await;
    });
    *state = SessionState::Processing(RunningPipeline { rx, handle });
    true
}

pub async fn handle_socket(mut socket: WebSocket, clients: ServiceClients) {
    info!("WebSocket client connected");
    let mut state = SessionState::Idle;
    if !send_json(&mut socket, &ServerMessage::Status { state: "idle" }).await {
        return;
    }

    loop {
        let no_speech_deadline = match &state {
            SessionState::Listening(sess) if !sess.speech_started => Some(sess.no_speech_deadline),
            _ => None,
        };

        tokio::select! {
            maybe_frame = socket.recv() => {
                let Some(Ok(frame)) = maybe_frame else {
                    break;
                };

                match frame {
                    Message::Binary(chunk) => {
                        let mut should_process = false;
                        if let SessionState::Listening(sess) = &mut state {
                            let remaining = MAX_AUDIO_BUFFER_BYTES.saturating_sub(sess.audio_buffer.len());
                            if remaining == 0 {
                                warn!("Audio buffer limit reached; auto-closing utterance");
                                should_process = true;
                            } else {
                                let take_len = chunk.len().min(remaining);
                                sess.audio_buffer.extend_from_slice(&chunk[..take_len]);
                                sess.vad_batch.extend_from_slice(&chunk[..take_len]);

                                if sess.audio_buffer.len() >= MAX_AUDIO_BUFFER_BYTES {
                                    warn!("Audio buffer reached 30s limit; transitioning to processing");
                                    should_process = true;
                                } else if sess.vad_batch.len() >= VAD_STREAM_BATCH_BYTES {
                                    let batch = std::mem::take(&mut sess.vad_batch);
                                    match clients.vad_stream_chunk(&sess.vad_session_id, &batch).await {
                                        Ok(ev) => {
                                            if ev.speech_started {
                                                sess.speech_started = true;
                                            }
                                            if ev.speech_ended {
                                                debug!("Server streaming VAD detected end of speech");
                                                should_process = true;
                                            }
                                        }
                                        Err(err) => {
                                            warn!("Streaming VAD chunk check failed: {err}");
                                        }
                                    }
                                }
                            }
                        }

                        if should_process {
                            let utterance = match &mut state {
                                SessionState::Listening(sess) => std::mem::take(&mut sess.audio_buffer),
                                _ => Vec::new(),
                            };
                            if !transition_to_processing(&mut socket, &mut state, &clients, utterance).await {
                                break;
                            }
                        }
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
                                if !begin_listening(&mut socket, &mut state, &clients).await {
                                    break;
                                }
                            }
                            Ok(ClientMessage::Cancel) => {
                                cleanup_state(&mut state, &clients).await;
                                if !send_json(&mut socket, &ServerMessage::Status { state: "idle" }).await {
                                    break;
                                }
                            }
                            Ok(ClientMessage::EndOfSpeech) => {
                                match &mut state {
                                    SessionState::Listening(sess) => {
                                        let utterance = std::mem::take(&mut sess.audio_buffer);
                                        if !transition_to_processing(&mut socket, &mut state, &clients, utterance).await {
                                            break;
                                        }
                                    }
                                    SessionState::Processing(_) => {
                                        // Utterance already auto-closed by server streaming VAD; ignore duplicate.
                                        debug!("Ignoring EndOfSpeech while already processing");
                                    }
                                    SessionState::Idle => {
                                        if !send_json(&mut socket, &ServerMessage::NoSpeech).await
                                            || !send_json(&mut socket, &ServerMessage::Status { state: "idle" }).await
                                        {
                                            break;
                                        }
                                    }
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

            pipeline_event = async {
                match &mut state {
                    SessionState::Processing(pipe) => pipe.rx.recv().await,
                    _ => std::future::pending().await,
                }
            } => {
                match pipeline_event {
                    Some(PipelineOutput::Json(msg)) => {
                        if !send_json(&mut socket, &msg).await {
                            break;
                        }
                    }
                    Some(PipelineOutput::Binary(bytes)) => {
                        if socket.send(Message::Binary(bytes)).await.is_err() {
                            break;
                        }
                    }
                    Some(PipelineOutput::Finished) | None => {
                        state = SessionState::Idle;
                    }
                }
            }

            _ = async {
                match no_speech_deadline {
                    Some(deadline) => tokio::time::sleep_until(deadline).await,
                    None => std::future::pending().await,
                }
            } => {
                debug!("Listening no-speech timeout elapsed");
                let utterance = match &mut state {
                    SessionState::Listening(sess) => std::mem::take(&mut sess.audio_buffer),
                    _ => Vec::new(),
                };
                if !transition_to_processing(&mut socket, &mut state, &clients, utterance).await {
                    break;
                }
            }
        }
    }

    cleanup_state(&mut state, &clients).await;
    info!("WebSocket client disconnected");
}

async fn run_utterance_pipeline(
    clients: ServiceClients,
    utterance: Vec<u8>,
    tx: mpsc::UnboundedSender<PipelineOutput>,
) {
    debug!("Running VAD on {} PCM bytes", utterance.len());
    let trimmed_pcm = match clients.run_vad(&utterance).await {
        Ok(Some(pcm)) => pcm,
        Ok(None) => {
            let _ = tx.send(PipelineOutput::Json(ServerMessage::NoSpeech));
            let _ = tx.send(PipelineOutput::Json(ServerMessage::Status {
                state: "idle",
            }));
            let _ = tx.send(PipelineOutput::Finished);
            return;
        }
        Err(err) => {
            emit_pipeline_error(&tx, err);
            return;
        }
    };

    debug!("Running STT on {} trimmed PCM bytes", trimmed_pcm.len());
    let transcript = match clients.run_stt(&trimmed_pcm).await {
        Ok(text) if !text.is_empty() => text,
        Ok(_) => {
            let _ = tx.send(PipelineOutput::Json(ServerMessage::NoSpeech));
            let _ = tx.send(PipelineOutput::Json(ServerMessage::Status {
                state: "idle",
            }));
            let _ = tx.send(PipelineOutput::Finished);
            return;
        }
        Err(err) => {
            emit_pipeline_error(&tx, err);
            return;
        }
    };

    let _ = tx.send(PipelineOutput::Json(ServerMessage::Transcript {
        text: transcript.clone(),
    }));

    debug!("Calling LLM for transcript: {transcript}");
    let reply_text = match clients.run_llm(&transcript).await {
        Ok(text) => text,
        Err(err) => {
            emit_pipeline_error(&tx, err);
            return;
        }
    };

    let _ = tx.send(PipelineOutput::Json(ServerMessage::LlmResponse {
        text: reply_text.clone(),
    }));

    debug!("Running TTS on LLM reply");
    let wav_audio = match clients.run_tts(&reply_text).await {
        Ok(bytes) => bytes,
        Err(err) => {
            emit_pipeline_error(&tx, err);
            return;
        }
    };

    let _ = tx.send(PipelineOutput::Json(ServerMessage::Status {
        state: "speaking",
    }));
    let _ = tx.send(PipelineOutput::Json(ServerMessage::AudioStart {
        format: "wav",
    }));
    let _ = tx.send(PipelineOutput::Binary(wav_audio));
    let _ = tx.send(PipelineOutput::Json(ServerMessage::AudioEnd));
    let _ = tx.send(PipelineOutput::Json(ServerMessage::Status {
        state: "idle",
    }));
    let _ = tx.send(PipelineOutput::Finished);
}

fn emit_pipeline_error(tx: &mpsc::UnboundedSender<PipelineOutput>, message: String) {
    error!("Pipeline error: {message}");
    let _ = tx.send(PipelineOutput::Json(ServerMessage::Error { message }));
    let _ = tx.send(PipelineOutput::Json(ServerMessage::Status {
        state: "idle",
    }));
    let _ = tx.send(PipelineOutput::Finished);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_client_control_messages() {
        assert_eq!(
            serde_json::from_str::<ClientMessage>(r#"{"type":"start_listening"}"#).unwrap(),
            ClientMessage::StartListening
        );
        assert_eq!(
            serde_json::from_str::<ClientMessage>(r#"{"type":"end_of_speech"}"#).unwrap(),
            ClientMessage::EndOfSpeech
        );
        assert_eq!(
            serde_json::from_str::<ClientMessage>(r#"{"type":"cancel"}"#).unwrap(),
            ClientMessage::Cancel
        );
        assert_eq!(
            serde_json::from_str::<ClientMessage>(r#"{"type":"ping"}"#).unwrap(),
            ClientMessage::Ping
        );
    }

    #[test]
    fn serializes_server_status_message() {
        let json = serde_json::to_string(&ServerMessage::Status {
            state: "processing",
        })
        .unwrap();
        assert_eq!(json, r#"{"type":"status","state":"processing"}"#);
    }
}
