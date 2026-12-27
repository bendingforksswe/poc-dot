"""Unit and protocol tests for the FossDot PC simulator (hardware-independent)."""

from __future__ import annotations

import asyncio
import io
import json
import struct
import tempfile
import unittest
import wave
from pathlib import Path

import websockets
from audio_io import (
    AudioDeviceInfo,
    compute_rms_level,
    mono_to_stereo_i16,
    resample_mono_i16,
    resolve_device_index,
    wav_to_pcm16k,
)
from config_store import parse_device_spec, resolve_config, save_local_devices
from gui import LedState, compute_ring_visuals, resolve_led_state
from simulate import run_session


def _make_wav_bytes(rate: int, channels: int, samples_per_channel: list[int]) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        interleaved = []
        for s in samples_per_channel:
            for _ in range(channels):
                interleaved.append(s)
        wf.writeframes(struct.pack(f"<{len(interleaved)}h", *interleaved))
    return buf.getvalue()


class SimulatorUnitTests(unittest.TestCase):
    def test_config_priority_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / ".device_config.json"
            save_local_devices(input_device=2, output_device="External Speakers", path=cfg_file)

            # Saved JSON applies when CLI and env are unset
            resolved_saved = resolve_config(config_path=cfg_file, environ={})
            self.assertEqual(resolved_saved.input_device, 2)
            self.assertEqual(resolved_saved.output_device, "External Speakers")

            # Environment overrides saved JSON
            resolved_env = resolve_config(
                config_path=cfg_file,
                environ={
                    "SIM_INPUT_DEVICE": "0",
                    "SIM_OUTPUT_DEVICE": "Headphones",
                    "SIM_WAKEWORD_MODEL": "okay_nabu",
                },
            )
            self.assertEqual(resolved_env.input_device, 0)
            self.assertEqual(resolved_env.output_device, "Headphones")
            self.assertEqual(resolved_env.wakeword_model, "okay_nabu")

            # CLI overrides environment and saved JSON
            resolved_cli = resolve_config(
                cli_input_device="USB Mic",
                cli_output_device="default",
                cli_wakeword_model="hey_jarvis",
                config_path=cfg_file,
                environ={"SIM_INPUT_DEVICE": "0", "SIM_OUTPUT_DEVICE": "Headphones"},
            )
            self.assertEqual(resolved_cli.input_device, "USB Mic")
            self.assertIsNone(resolved_cli.output_device)
            self.assertEqual(resolved_cli.wakeword_model, "hey_jarvis")

    def test_parse_device_spec(self) -> None:
        self.assertIsNone(parse_device_spec(None))
        self.assertIsNone(parse_device_spec("default"))
        self.assertIsNone(parse_device_spec("  "))
        self.assertEqual(parse_device_spec("3"), 3)
        self.assertEqual(parse_device_spec("MacBook Pro"), "MacBook Pro")

    def test_wav_conversion_and_rms(self) -> None:
        # 48 kHz stereo -> 16 kHz mono (3:1 downsampling)
        src_samples = [10000 if (i % 20 < 10) else -10000 for i in range(4800)]
        wav_bytes = _make_wav_bytes(rate=48000, channels=2, samples_per_channel=src_samples)
        pcm_16k = wav_to_pcm16k(wav_bytes)
        self.assertEqual(len(pcm_16k), 1600 * 2)

        self.assertEqual(compute_rms_level(b"\x00" * 640), 0.0)
        self.assertGreater(compute_rms_level(pcm_16k[:640]), 0.5)
        self.assertEqual(resample_mono_i16(b"", 48000, 16000), b"")
        stereo = mono_to_stereo_i16(struct.pack("<2h", 100, -200))
        self.assertEqual(struct.unpack("<4h", stereo), (100, 100, -200, -200))

    def test_resolve_device_index(self) -> None:
        devices = [
            AudioDeviceInfo(0, "MacBook Pro Microphone", 1, 0, 48000, is_default_input=True),
            AudioDeviceInfo(1, "MacBook Pro Speakers", 0, 2, 48000, is_default_output=True),
            AudioDeviceInfo(2, "USB Headset", 1, 2, 16000),
        ]
        self.assertIsNone(resolve_device_index(None, "input", devices))
        self.assertEqual(resolve_device_index(0, "input", devices), 0)
        self.assertIsNone(resolve_device_index(1, "input", devices))  # output-only device
        self.assertEqual(resolve_device_index("headset", "output", devices), 2)
        self.assertIsNone(resolve_device_index("unplugged", "input", devices))

    def test_six_led_states_and_fade_visuals(self) -> None:
        # 1. Disconnected (red blinking)
        self.assertEqual(resolve_led_state(False, False, "idle", False), LedState.DISCONNECTED)
        v_on = compute_ring_visuals(LedState.DISCONNECTED, elapsed_sec=0.05)
        v_off = compute_ring_visuals(LedState.DISCONNECTED, elapsed_sec=0.40)
        self.assertTrue(v_on["lit"])
        self.assertFalse(v_off["lit"])

        # 2. Muted (solid red, overrides disconnected and speaking)
        self.assertEqual(resolve_led_state(False, True, "listening", True), LedState.MUTED)
        v_mute = compute_ring_visuals(LedState.MUTED, elapsed_sec=0.5)
        self.assertEqual(v_mute["ring_color"], "#dc2626")

        # 3. Idle (off)
        self.assertEqual(resolve_led_state(True, False, "idle", False), LedState.IDLE)
        self.assertFalse(compute_ring_visuals(LedState.IDLE, elapsed_sec=1.0)["lit"])

        # 4. Listening (solid blue)
        self.assertEqual(resolve_led_state(True, False, "listening", False), LedState.LISTENING)
        self.assertEqual(
            compute_ring_visuals(LedState.LISTENING, elapsed_sec=1.0)["ring_color"],
            "#3b82f6",
        )

        # 5. Processing (fade-in / fade-out smooth blue transition)
        self.assertEqual(resolve_led_state(True, False, "processing", False), LedState.PROCESSING)
        v_start = compute_ring_visuals(LedState.PROCESSING, elapsed_sec=0.0)
        v_mid = compute_ring_visuals(LedState.PROCESSING, elapsed_sec=0.45)
        v_peak = compute_ring_visuals(LedState.PROCESSING, elapsed_sec=0.91)
        self.assertNotEqual(v_start["ring_color"], v_mid["ring_color"])
        self.assertNotEqual(v_mid["ring_color"], v_peak["ring_color"])
        self.assertGreater(v_peak["ring_scale"], v_start["ring_scale"])

        # 6. Speaking (stays in SPEAKING while local speaker is playing even if server sent idle)
        self.assertEqual(resolve_led_state(True, False, "idle", True), LedState.SPEAKING)
        v_quiet = compute_ring_visuals(LedState.SPEAKING, elapsed_sec=0.0, rms_level=0.0)
        v_loud = compute_ring_visuals(LedState.SPEAKING, elapsed_sec=0.0, rms_level=0.9)
        self.assertGreater(v_loud["ring_scale"], v_quiet["ring_scale"])
        self.assertGreater(v_loud["glow_scale"], v_quiet["glow_scale"])

    def test_streaming_session_handles_server_vad_autoclose(self) -> None:
        reply_wav = _make_wav_bytes(rate=16000, channels=1, samples_per_channel=[1000] * 320)

        async def _mock_server(ws) -> None:
            await ws.send(json.dumps({"type": "status", "state": "idle"}))
            first = json.loads(await ws.recv())
            self.assertEqual(first["type"], "start_listening")
            await ws.send(json.dumps({"type": "status", "state": "listening"}))

            # Receive 3 chunks, then simulate server Silero VAD auto-closing listening -> processing
            received_chunks = 0
            while received_chunks < 3:
                frame = await ws.recv()
                if isinstance(frame, bytes):
                    received_chunks += 1

            await ws.send(json.dumps({"type": "status", "state": "processing"}))
            await ws.send(json.dumps({"type": "transcript", "text": "ciao fossdot"}))
            await ws.send(json.dumps({"type": "llm_response", "text": "ciao a te"}))
            await ws.send(json.dumps({"type": "status", "state": "speaking"}))
            await ws.send(json.dumps({"type": "audio_start", "format": "wav"}))
            await ws.send(reply_wav)
            await ws.send(json.dumps({"type": "audio_end"}))
            await ws.send(json.dumps({"type": "status", "state": "idle"}))

        async def _scenario() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                out_wav = Path(tmp) / "out.wav"
                async with websockets.serve(_mock_server, "127.0.0.1", 0) as srv:
                    port = srv.sockets[0].getsockname()[1]
                    pcm = b"\x10\x00" * (512 * 20)  # 20 chunks available, server closes at 3
                    await run_session(
                        ws_url=f"ws://127.0.0.1:{port}",
                        pcm_audio=pcm,
                        output_path=out_wav,
                        realtime=False,
                    )
                self.assertTrue(out_wav.exists())
                self.assertEqual(out_wav.read_bytes(), reply_wav)

        asyncio.run(_scenario())


if __name__ == "__main__":
    unittest.main()
