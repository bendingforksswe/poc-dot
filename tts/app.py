"""Piper TTS microservice for FossDot PoC."""

import io
import os
import urllib.request
import wave
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from piper_tts.voice import PiperVoice
from pydantic import BaseModel, Field

PIPER_VOICE = os.getenv("PIPER_VOICE", "it_IT-paola-medium")
DATA_DIR = Path(os.getenv("PIPER_DATA_DIR", "/models"))
HF_VOICES_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


def _voice_urls(voice_name: str) -> tuple[str, str]:
    """Build HuggingFace URLs from a Piper voice ID like `it_IT-paola-medium`."""
    try:
        locale, speaker, quality = voice_name.split("-", 2)
        lang = locale.split("_")[0]
    except ValueError as exc:
        raise ValueError(
            f"Invalid PIPER_VOICE format '{voice_name}', "
            "expected '<lang>_<REGION>-<speaker>-<quality>'"
        ) from exc

    base = f"{HF_VOICES_BASE}/{lang}/{locale}/{speaker}/{quality}/{voice_name}"
    return f"{base}.onnx", f"{base}.onnx.json"


def _ensure_voice_downloaded(voice_name: str) -> Path:
    """Download Piper .onnx and .onnx.json into DATA_DIR if missing."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path = DATA_DIR / f"{voice_name}.onnx"
    json_path = DATA_DIR / f"{voice_name}.onnx.json"

    if onnx_path.exists() and json_path.exists():
        return onnx_path

    onnx_url, json_url = _voice_urls(voice_name)
    for url, dest in ((onnx_url, onnx_path), (json_url, json_path)):
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(dest)

    return onnx_path


_voice: PiperVoice | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Download if needed and load the Piper voice model into memory."""
    global _voice
    onnx_path = _ensure_voice_downloaded(PIPER_VOICE)
    _voice = PiperVoice.load(str(onnx_path))
    yield


app = FastAPI(title="FossDot TTS Service", lifespan=lifespan)


class SynthesizeRequest(BaseModel):
    """Input payload for speech synthesis."""

    text: str = Field(..., min_length=1, max_length=2000)


@app.get("/health")
def health() -> dict:
    """Return service health status."""
    return {
        "status": "ok" if _voice is not None else "loading",
        "service": "tts",
        "voice": PIPER_VOICE,
    }


@app.post("/synthesize")
def synthesize(payload: SynthesizeRequest) -> Response:
    """Synthesize input text to WAV audio using Piper."""
    if _voice is None:
        raise HTTPException(status_code=503, detail="TTS voice model not loaded")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        _voice.synthesize_wav(payload.text, wav_file)

    return Response(content=buf.getvalue(), media_type="audio/wav")
