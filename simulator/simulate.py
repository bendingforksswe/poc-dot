"""Simulated FossDot device client (live GUI/mic/speaker/wake-word + headless CLI test modes)."""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
import threading
from pathlib import Path

import websockets
from audio_io import (
    TARGET_RATE,
    AudioDeviceInfo,
    MicStream,
    SpeakerPlayer,
    list_audio_devices,
    resample_mono_i16,
    wav_to_pcm16k,
)
from config_store import (
    DeviceSpec,
    resolve_config,
    save_local_devices,
)
from gui import STATE_LABELS_IT, SimulatorWindow, resolve_led_state
from wakeword import WakeWordDetector

CHUNK_SAMPLES = 512  # 32 ms frames at 16 kHz
HEARTBEAT_INTERVAL_SEC = 15.0
MAX_RECONNECT_DELAY_SEC = 10.0

# Backward-compatible aliases for existing imports/tests
_resample_mono_i16 = resample_mono_i16
_wav_to_pcm16k = wav_to_pcm16k


def _synthesize_test_audio(tts_url: str, phrase: str) -> bytes:
    """Ask the local TTS service to generate test speech so no mic/WAV is needed."""
    import urllib.request

    req = urllib.request.Request(
        f"{tts_url.rstrip('/')}/synthesize",
        data=json.dumps({"text": phrase}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return wav_to_pcm16k(resp.read())


async def run_session(
    ws_url: str,
    pcm_audio: bytes,
    output_path: Path | None,
    play_audio: bool = False,
    output_device: DeviceSpec = None,
    realtime: bool = True,
) -> None:
    """Stream PCM audio over WebSocket in real-time chunks and save/play the response WAV."""
    print(f"Connecting to {ws_url} ...")
    chunk_bytes = CHUNK_SAMPLES * 2
    frame_delay = (CHUNK_SAMPLES / TARGET_RATE) if realtime else 0.005
    server_auto_closed = asyncio.Event()
    pending_messages: asyncio.Queue = asyncio.Queue()

    async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
        initial = await ws.recv()
        print(f"<- {initial}")

        async def _reader() -> None:
            while True:
                try:
                    msg = await ws.recv()
                except websockets.ConnectionClosed:
                    break
                await pending_messages.put(msg)
                if isinstance(msg, str):
                    try:
                        payload = json.loads(msg)
                    except json.JSONDecodeError:
                        continue
                    if payload.get("type") == "status" and payload.get("state") == "processing":
                        server_auto_closed.set()

        reader_task = asyncio.create_task(_reader())
        try:
            await ws.send(json.dumps({"type": "start_listening"}))
            print("-> start_listening")

            sent_bytes = 0
            for offset in range(0, len(pcm_audio), chunk_bytes):
                if server_auto_closed.is_set():
                    break
                piece = pcm_audio[offset : offset + chunk_bytes]
                await ws.send(piece)
                sent_bytes += len(piece)
                await asyncio.sleep(frame_delay)

            if not server_auto_closed.is_set():
                await ws.send(json.dumps({"type": "end_of_speech"}))
                print(f"-> end_of_speech ({sent_bytes} bytes sent)")
            else:
                print(f"-> [server VAD closed utterance after {sent_bytes} bytes]")

            expecting_audio = False
            received_wav: bytes | None = None
            while True:
                msg = await pending_messages.get()
                if isinstance(msg, bytes):
                    if expecting_audio:
                        received_wav = msg
                        if output_path is not None:
                            output_path.write_bytes(msg)
                            print(f"<- [binary WAV] saved {len(msg)} bytes to {output_path}")
                        else:
                            print(f"<- [binary WAV] received {len(msg)} bytes")
                    else:
                        print(f"<- [unexpected binary {len(msg)} bytes]")
                    continue

                print(f"<- {msg}")
                data = json.loads(msg)
                msg_type = data.get("type")
                if msg_type == "audio_start":
                    expecting_audio = True
                elif msg_type == "audio_end":
                    expecting_audio = False
                elif msg_type in ("no_speech", "error"):
                    break
                elif msg_type == "status" and data.get("state") == "idle" and not expecting_audio:
                    break
        finally:
            reader_task.cancel()

    if play_audio and received_wav:
        done = threading.Event()
        player = SpeakerPlayer(device=output_device)
        print("Playing response on speaker ...")
        player.play_wav(received_wav, on_done=lambda _interrupted: done.set())
        done.wait()


class LiveSimulatorController:
    """Coordinates live microphone, local wake word, speaker, auto-reconnecting WS, and GUI."""

    def __init__(
        self,
        ws_url: str,
        input_device: DeviceSpec,
        output_device: DeviceSpec,
        wakeword_model: str,
        wakeword_config: str | None,
        output_path: Path | None,
        barge_in_wakeword: bool = False,
        use_gui: bool = True,
    ) -> None:
        self._ws_url = ws_url
        self._output_path = output_path
        self._barge_in_wakeword = barge_in_wakeword
        self._use_gui = use_gui

        self._shutdown = threading.Event()
        self._state_lock = threading.Lock()
        self._connected = False
        self._muted = False
        self._server_state = "idle"
        self._local_playing = False
        self._last_console_led: str | None = None

        self._wakeword = WakeWordDetector(
            model_name_or_path=wakeword_model,
            config_path=wakeword_config,
        )
        self._speaker = SpeakerPlayer(device=output_device)
        self._mic = MicStream(on_chunk=self._on_mic_chunk, device=input_device)

        self._loop: asyncio.AbstractEventLoop | None = None
        self._outbound: asyncio.Queue | None = None
        self._active_ws = None
        self._gui: SimulatorWindow | None = None

    def _emit_log(self, text: str) -> None:
        print(text)
        if self._gui is not None:
            self._gui.append_log(text)

    def _push_ui_state(self) -> None:
        with self._state_lock:
            connected = self._connected
            muted = self._muted
            server_state = self._server_state
            local_playing = self._local_playing

        led = resolve_led_state(connected, muted, server_state, local_playing)
        if self._gui is not None:
            self._gui.update_state(
                connected=connected,
                muted=muted,
                server_state=server_state,
                local_playing=local_playing,
            )
        elif led != self._last_console_led:
            self._last_console_led = led
            print(f"[LED: {led.upper()}] {STATE_LABELS_IT.get(led, led)}")

    def _enqueue_ws(self, payload: object) -> None:
        loop = self._loop
        out_q = self._outbound
        if loop is None or out_q is None or self._shutdown.is_set():
            return

        def _put() -> None:
            if out_q.qsize() > 250 and isinstance(payload, bytes):
                # Drop oldest audio chunk if network stalls so latency does not accumulate.
                try:
                    out_q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            out_q.put_nowait(payload)

        try:
            loop.call_soon_threadsafe(_put)
        except RuntimeError:
            pass

    def _clear_outbound_audio(self) -> None:
        loop = self._loop
        out_q = self._outbound
        if loop is None or out_q is None:
            return

        def _drain() -> None:
            kept = []
            while not out_q.empty():
                try:
                    item = out_q.get_nowait()
                    if isinstance(item, str):
                        kept.append(item)
                except asyncio.QueueEmpty:
                    break
            for item in kept:
                out_q.put_nowait(item)

        try:
            loop.call_soon_threadsafe(_drain)
        except RuntimeError:
            pass

    def _on_mic_chunk(self, pcm_16k: bytes) -> None:
        with self._state_lock:
            if self._muted or not self._connected:
                return
            srv_state = self._server_state
            playing = self._local_playing

        if srv_state == "listening" and not playing:
            self._enqueue_ws(pcm_16k)
            return

        can_listen_wakeword = (srv_state == "idle" and not playing) or (
            self._barge_in_wakeword and (playing or srv_state == "processing")
        )
        if can_listen_wakeword and self._wakeword.process_pcm16k(pcm_16k):
            self._emit_log(f"[wakeword] Rilevata '{self._wakeword.active_label}' -> avvio ascolto")
            self._trigger_start_listening(from_barge_in=(playing or srv_state == "processing"))

    def _trigger_start_listening(self, from_barge_in: bool = False) -> None:
        if from_barge_in:
            self._speaker.stop()
        self._wakeword.reset()
        self._clear_outbound_audio()
        with self._state_lock:
            if not self._connected or self._muted:
                return
            self._local_playing = False
            self._server_state = "listening"
        self._push_ui_state()
        self._enqueue_ws(json.dumps({"type": "start_listening"}))

    def toggle_mute(self) -> None:
        with self._state_lock:
            self._muted = not self._muted
            now_muted = self._muted
            was_active = self._server_state in ("listening", "processing", "speaking")
            was_playing = self._local_playing
            if now_muted:
                self._local_playing = False
                if self._connected:
                    self._server_state = "idle"

        self._wakeword.reset()
        if now_muted:
            if was_playing:
                self._speaker.stop()
            self._clear_outbound_audio()
            if was_active:
                self._enqueue_ws(json.dumps({"type": "cancel"}))
            self._emit_log("[sim] Microfono in MUTO")
        else:
            self._emit_log("[sim] Microfono ATTIVO")
        self._push_ui_state()

    def handle_action_button(self) -> None:
        with self._state_lock:
            connected = self._connected
            muted = self._muted
            srv_state = self._server_state
            playing = self._local_playing

        if not connected:
            self._emit_log("[sim] Server non connesso.")
            return
        if muted:
            self._emit_log("[sim] Disattiva prima il pulsante Muto.")
            return

        if playing or srv_state in ("processing", "speaking"):
            self._emit_log("[sim] Barge-in: interruzione risposta e nuovo ascolto...")
            self._trigger_start_listening(from_barge_in=True)
        elif srv_state == "listening":
            self._clear_outbound_audio()
            self._enqueue_ws(json.dumps({"type": "end_of_speech"}))
        else:
            self._trigger_start_listening(from_barge_in=False)

    def change_devices(self, in_spec: DeviceSpec, out_spec: DeviceSpec) -> None:
        save_local_devices(in_spec, out_spec)
        self._speaker.set_device(out_spec)
        try:
            self._mic.switch_device(in_spec)
            self._emit_log(f"[audio] Aggiornati dispositivi (mic={in_spec}, out={out_spec})")
        except Exception as err:
            self._emit_log(f"[audio] Errore cambio microfono: {err}")

    def query_devices_for_ui(self) -> tuple[list[AudioDeviceInfo], DeviceSpec, DeviceSpec]:
        try:
            devs = list_audio_devices()
        except Exception as err:
            self._emit_log(f"[audio] {err}")
            devs = []
        return devs, self._mic.device_spec, self._speaker.device_spec

    def _on_playback_level(self, level: float) -> None:
        if self._gui is not None:
            self._gui.update_rms_level(level)

    def _on_playback_done(self, _interrupted: bool) -> None:
        self._wakeword.reset()
        with self._state_lock:
            self._local_playing = False
        self._push_ui_state()

    async def _ws_worker(self) -> None:
        self._loop = asyncio.get_running_loop()
        backoff = 1.0
        last_err_msg: str | None = None

        while not self._shutdown.is_set():
            self._outbound = asyncio.Queue()
            try:
                async with websockets.connect(
                    self._ws_url,
                    max_size=10 * 1024 * 1024,
                    open_timeout=5,
                ) as ws:
                    self._active_ws = ws
                    backoff = 1.0
                    last_err_msg = None
                    self._wakeword.reset()
                    with self._state_lock:
                        self._connected = True
                        self._server_state = "idle"
                    self._push_ui_state()
                    self._emit_log(f"[ws] Connesso a {self._ws_url}")

                    sender_task = asyncio.create_task(self._ws_sender(ws, self._outbound))
                    ping_task = asyncio.create_task(self._ws_heartbeat(ws))
                    try:
                        await self._ws_receiver(ws)
                    finally:
                        self._active_ws = None
                        sender_task.cancel()
                        ping_task.cancel()
                        await asyncio.gather(sender_task, ping_task, return_exceptions=True)
            except Exception as err:
                if not self._shutdown.is_set():
                    err_str = str(err)
                    if err_str != last_err_msg:
                        self._emit_log(
                            f"[ws] Server non raggiungibile ({err_str}); "
                            "continuo i tentativi in background..."
                        )
                        last_err_msg = err_str

            with self._state_lock:
                self._connected = False
                self._server_state = "idle"
            self._push_ui_state()

            if self._shutdown.is_set():
                break

            # Wait backoff in small steps so window close exits promptly.
            waited = 0.0
            while waited < backoff and not self._shutdown.is_set():
                await asyncio.sleep(0.2)
                waited += 0.2
            backoff = min(MAX_RECONNECT_DELAY_SEC, backoff * 2.0)

    async def _ws_sender(self, ws, out_q: asyncio.Queue) -> None:
        while not self._shutdown.is_set():
            item = await out_q.get()
            if item is None:
                break
            await ws.send(item)

    async def _ws_heartbeat(self, ws) -> None:
        while not self._shutdown.is_set():
            await asyncio.sleep(HEARTBEAT_INTERVAL_SEC)
            await ws.send(json.dumps({"type": "ping"}))

    async def _ws_receiver(self, ws) -> None:
        expecting_audio = False
        while not self._shutdown.is_set():
            msg = await ws.recv()
            if isinstance(msg, bytes):
                if not expecting_audio:
                    continue
                if self._output_path is not None:
                    try:
                        self._output_path.write_bytes(msg)
                    except OSError as err:
                        self._emit_log(f"[sim] Impossibile salvare {self._output_path}: {err}")

                with self._state_lock:
                    is_muted = self._muted
                    if not is_muted:
                        self._local_playing = True
                self._push_ui_state()

                if not is_muted:
                    self._speaker.play_wav(
                        msg,
                        on_level=self._on_playback_level,
                        on_done=self._on_playback_done,
                        on_log=self._emit_log,
                    )
                continue

            try:
                data = json.loads(msg)
            except json.JSONDecodeError:
                continue

            msg_type = data.get("type")
            if msg_type == "status":
                new_state = str(data.get("state", "idle"))
                if new_state in ("processing", "speaking", "idle"):
                    self._clear_outbound_audio()
                    self._wakeword.reset()
                with self._state_lock:
                    self._server_state = new_state
                self._push_ui_state()
            elif msg_type == "transcript":
                self._emit_log(f"Tu: {data.get('text', '')}")
            elif msg_type == "llm_response":
                self._emit_log(f"FossDot: {data.get('text', '')}")
            elif msg_type == "audio_start":
                expecting_audio = True
            elif msg_type == "audio_end":
                expecting_audio = False
            elif msg_type == "no_speech":
                self._emit_log("[vad] Nessun parlato rilevato.")
            elif msg_type == "error":
                self._emit_log(f"[errore] {data.get('message', 'Errore sconosciuto')}")

    def request_stop(self) -> None:
        """Signal-safe shutdown request (safe to call from SIGINT handler)."""
        self._shutdown.set()
        if self._gui is not None:
            self._gui.request_close()

    def stop(self) -> None:
        self._shutdown.set()
        self._mic.stop()
        self._speaker.stop()
        if self._loop is not None and self._outbound is not None:
            try:
                self._loop.call_soon_threadsafe(self._outbound.put_nowait, None)
                if self._active_ws is not None:
                    ws = self._active_ws
                    self._loop.call_soon_threadsafe(lambda: asyncio.create_task(ws.close()))
            except RuntimeError:
                pass
        if self._gui is not None:
            self._gui.request_close()

    def run(self) -> None:
        ws_thread = threading.Thread(
            target=lambda: asyncio.run(self._ws_worker()),
            daemon=True,
        )

        if self._use_gui:
            self._gui = SimulatorWindow(
                on_toggle_mute=self.toggle_mute,
                on_action_button=self.handle_action_button,
                on_devices_changed=self.change_devices,
                on_refresh_devices=self.query_devices_for_ui,
                on_close=self.stop,
                wakeword_label=self._wakeword.active_label,
                ws_url=self._ws_url,
            )
            if self._barge_in_wakeword:
                self._gui.append_log(
                    "[avviso] Barge-in vocale attivo: senza cuffie "
                    "l'altoparlante può rientrare nel microfono."
                )
            try:
                self._mic.start()
            except Exception as err:
                self._emit_log(f"[audio] Attenzione: microfono non avviato ({err}).")
            ws_thread.start()
            self._push_ui_state()
            try:
                self._gui.run()
            finally:
                self.stop()
                ws_thread.join(timeout=1.5)
        else:
            try:
                self._mic.start()
            except Exception as err:
                print(f"[audio] Attenzione: microfono non avviato ({err}).")
            ws_thread.start()
            print(
                f"Modalità live console attiva (wake word: {self._wakeword.active_label}). "
                "Premi INVIO per ascoltare/interrompere, 'm'+INVIO per muto, Ctrl+C per uscire."
            )
            self._push_ui_state()
            try:
                while not self._shutdown.is_set():
                    line = sys.stdin.readline()
                    if not line:
                        break
                    cmd = line.strip().lower()
                    if cmd == "m":
                        self.toggle_mute()
                    elif cmd in ("q", "quit", "exit"):
                        break
                    else:
                        self.handle_action_button()
            except KeyboardInterrupt:
                pass
            finally:
                self.stop()
                ws_thread.join(timeout=1.5)


def _print_audio_devices() -> int:
    devices = list_audio_devices()
    print("=== Dispositivi di INPUT (Microfoni) ===")
    in_count = 0
    for d in devices:
        if d.max_input_channels > 0:
            print(f"  {d.label('input')}  [{d.default_samplerate} Hz, ch={d.max_input_channels}]")
            in_count += 1
    if in_count == 0:
        print("  (nessun microfono rilevato)")

    print("\n=== Dispositivi di OUTPUT (Altoparlanti) ===")
    out_count = 0
    for d in devices:
        if d.max_output_channels > 0:
            print(f"  {d.label('output')}  [{d.default_samplerate} Hz, ch={d.max_output_channels}]")
            out_count += 1
    if out_count == 0:
        print("  (nessun altoparlante rilevato)")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FossDot PoC WebSocket device simulator")
    parser.add_argument("--ws-url", default="ws://127.0.0.1:8080/ws", help="Server WebSocket URL")
    parser.add_argument("--tts-url", default="http://127.0.0.1:8003", help="TTS URL for --text-tts")
    parser.add_argument("--output", default="output.wav", help="Path to save server response WAV")
    parser.add_argument(
        "--no-save-wav",
        action="store_true",
        help="Do not write server response WAV to disk in live mode",
    )

    parser.add_argument(
        "--list-devices",
        action="store_true",
        help="List host microphone and speaker devices and exit",
    )
    parser.add_argument(
        "--input-device",
        type=str,
        default=None,
        help="Input microphone index or name substring (overrides SIM_INPUT_DEVICE / saved config)",
    )
    parser.add_argument(
        "--output-device",
        type=str,
        default=None,
        help="Output speaker index or name substring (overrides SIM_OUTPUT_DEVICE / saved config)",
    )
    parser.add_argument(
        "--wakeword-model",
        type=str,
        default=None,
        help="Wake word model (hey_jarvis, okay_nabu, alexa, none, or .tflite/.json path)",
    )
    parser.add_argument(
        "--wakeword-config",
        type=str,
        default=None,
        help="Path to custom microWakeWord JSON config (e.g. Fossdot.json)",
    )
    parser.add_argument(
        "--barge-in-wakeword",
        action="store_true",
        help="Keep wake word active during TTS playback (recommended only with headphones)",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Run live microphone/speaker mode in terminal without opening the Tkinter window",
    )
    parser.add_argument(
        "--play",
        action="store_true",
        help="Also play the response WAV on speaker in headless test modes (--input/--text-tts)",
    )

    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument(
        "--live",
        action="store_true",
        help="Run interactive live device simulator with LED ring GUI (default)",
    )
    group.add_argument("--input", type=Path, help="Input WAV file (any 16-bit mono/stereo rate)")
    group.add_argument(
        "--text-tts",
        type=str,
        help="Generate synthetic speech via local TTS and stream it as user voice",
    )
    group.add_argument(
        "--silence",
        action="store_true",
        help="Send 1.5s of silence to verify VAD no_speech handling",
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.list_devices:
        raise SystemExit(_print_audio_devices())

    cfg = resolve_config(
        cli_input_device=args.input_device,
        cli_output_device=args.output_device,
        cli_wakeword_model=args.wakeword_model,
        cli_wakeword_config=args.wakeword_config,
    )
    out_path = None if args.no_save_wav else Path(args.output)

    # Batch / CI headless modes
    if args.input or args.text_tts or args.silence:
        if args.input:
            pcm = wav_to_pcm16k(args.input.read_bytes())
        elif args.text_tts:
            print(f"Generating test speech via {args.tts_url} ...")
            pcm = _synthesize_test_audio(args.tts_url, args.text_tts)
        else:
            pcm = b"\x00" * (TARGET_RATE * 2 * 3 // 2)

        asyncio.run(
            run_session(
                ws_url=args.ws_url,
                pcm_audio=pcm,
                output_path=out_path,
                play_audio=args.play,
                output_device=cfg.output_device,
            )
        )
        return

    # Live mode (GUI by default, or --no-gui console)
    controller = LiveSimulatorController(
        ws_url=args.ws_url,
        input_device=cfg.input_device,
        output_device=cfg.output_device,
        wakeword_model=cfg.wakeword_model,
        wakeword_config=cfg.wakeword_config,
        output_path=out_path,
        barge_in_wakeword=args.barge_in_wakeword,
        use_gui=not args.no_gui,
    )
    if not args.no_gui:
        signal.signal(signal.SIGINT, lambda *_a: controller.request_stop())
    controller.run()


if __name__ == "__main__":
    main()
