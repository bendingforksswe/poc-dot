"""Simulated ESP32 WebSocket client for FossDot PoC end-to-end verification."""

import argparse
import asyncio
import io
import json
import struct
import urllib.request
import wave
from pathlib import Path

import websockets

TARGET_RATE = 16000
CHUNK_SAMPLES = 512  # 32 ms frames at 16 kHz


def _resample_mono_i16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linearly resample 16-bit signed mono PCM to dst_rate."""
    if src_rate == dst_rate:
        return pcm_bytes

    n_src = len(pcm_bytes) // 2
    if n_src == 0:
        return b""

    samples = struct.unpack(f"<{n_src}h", pcm_bytes)
    n_dst = max(1, int(n_src * dst_rate / src_rate))
    out = []
    ratio = src_rate / dst_rate
    for i in range(n_dst):
        pos = i * ratio
        idx = int(pos)
        frac = pos - idx
        s0 = samples[idx]
        s1 = samples[min(idx + 1, n_src - 1)]
        val = int(s0 + (s1 - s0) * frac)
        out.append(max(-32768, min(32767, val)))

    return struct.pack(f"<{len(out)}h", *out)


def _wav_to_pcm16k(wav_bytes: bytes) -> bytes:
    """Decode WAV bytes and convert to 16 kHz 16-bit mono PCM."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Unsupported sample width {sampwidth * 8}-bit (expected 16-bit)")

    if channels == 2:
        n_frames = len(raw) // 4
        stereo = struct.unpack(f"<{n_frames * 2}h", raw)
        mono = [((stereo[i] + stereo[i + 1]) // 2) for i in range(0, len(stereo), 2)]
        raw = struct.pack(f"<{len(mono)}h", *mono)
    elif channels != 1:
        raise ValueError(f"Unsupported channel count: {channels}")

    return _resample_mono_i16(raw, rate, TARGET_RATE)


def _synthesize_test_audio(tts_url: str, phrase: str) -> bytes:
    """Ask the local TTS service to generate test speech so no mic/WAV is needed."""
    req = urllib.request.Request(
        f"{tts_url.rstrip('/')}/synthesize",
        data=json.dumps({"text": phrase}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return _wav_to_pcm16k(resp.read())


async def run_session(ws_url: str, pcm_audio: bytes, output_path: Path) -> None:
    """Stream PCM audio over WebSocket and save the synthesized response WAV."""
    print(f"Connecting to {ws_url} ...")
    async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
        # Read initial idle status
        initial = await ws.recv()
        print(f"<- {initial}")

        await ws.send(json.dumps({"type": "start_listening"}))
        print("-> start_listening")

        chunk_bytes = CHUNK_SAMPLES * 2
        for offset in range(0, len(pcm_audio), chunk_bytes):
            await ws.send(pcm_audio[offset : offset + chunk_bytes])
            await asyncio.sleep(0.01)

        await ws.send(json.dumps({"type": "end_of_speech"}))
        print(f"-> end_of_speech ({len(pcm_audio)} bytes sent)")

        expecting_audio = False
        while True:
            msg = await ws.recv()
            if isinstance(msg, bytes):
                if expecting_audio:
                    output_path.write_bytes(msg)
                    print(f"<- [binary WAV] saved {len(msg)} bytes to {output_path}")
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


def main() -> None:
    parser = argparse.ArgumentParser(description="FossDot PoC WebSocket simulator")
    parser.add_argument("--ws-url", default="ws://127.0.0.1:8080/ws", help="Server WebSocket URL")
    parser.add_argument("--tts-url", default="http://127.0.0.1:8003", help="TTS URL for --text-tts")
    parser.add_argument("--output", default="output.wav", help="Path to save server response WAV")

    group = parser.add_mutually_exclusive_group(required=True)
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

    args = parser.parse_args()

    if args.input:
        pcm = _wav_to_pcm16k(args.input.read_bytes())
    elif args.text_tts:
        print(f"Generating test speech via {args.tts_url} ...")
        pcm = _synthesize_test_audio(args.tts_url, args.text_tts)
    else:
        pcm = b"\x00" * (TARGET_RATE * 2 * 3 // 2)

    asyncio.run(run_session(args.ws_url, pcm, Path(args.output)))


if __name__ == "__main__":
    main()
