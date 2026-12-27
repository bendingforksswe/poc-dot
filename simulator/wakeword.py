"""Local wake word detector wrapper around pymicro-wakeword (TFLite Micro)."""

from __future__ import annotations

import time
from pathlib import Path

from config_store import DEFAULT_WAKEWORD_MODEL

SLICE_10MS_BYTES = 160 * 2  # 10 ms of 16 kHz 16-bit mono PCM
DEFAULT_COOLDOWN_SEC = 1.5
LOCAL_MODELS_DIR = Path(__file__).resolve().parent / "models"


class WakeWordDetector:
    """Streaming wake word detector supporting built-in and custom ('Fossdot') models."""

    def __init__(
        self,
        model_name_or_path: str = DEFAULT_WAKEWORD_MODEL,
        config_path: str | None = None,
        cooldown_sec: float = DEFAULT_COOLDOWN_SEC,
    ) -> None:
        self._requested_model = model_name_or_path.strip()
        self._requested_config = config_path.strip() if config_path else None
        self._cooldown_sec = cooldown_sec
        self._buffer = bytearray()
        self._last_trigger_ts = 0.0
        self._enabled = self._requested_model.lower() not in ("none", "off", "disabled", "")
        self._active_label = "disattivata"
        self._mww = None
        self._features = None

        if self._enabled:
            self._load_engine()

    @property
    def enabled(self) -> bool:
        return self._enabled and self._mww is not None and self._features is not None

    @property
    def active_label(self) -> str:
        return self._active_label

    def _load_engine(self) -> None:
        try:
            from pymicro_wakeword import MicroWakeWord, MicroWakeWordFeatures, Model
        except ImportError as exc:
            print(
                f"[wakeword] 'pymicro-wakeword' non installato ({exc}). "
                "Attivazione vocale disabilitata; usa il pulsante 'Ascolta' nella GUI."
            )
            self._enabled = False
            self._active_label = "non installata (solo pulsante)"
            return

        self._features = MicroWakeWordFeatures()

        # 1. Explicit JSON config file (--wakeword-config)
        if self._requested_config:
            cfg = Path(self._requested_config).expanduser()
            if not cfg.exists():
                raise FileNotFoundError(f"Configurazione wake word non trovata: {cfg}")
            self._mww = MicroWakeWord.from_config(cfg)
            self._active_label = cfg.stem
            return

        # 2. Direct path to a .json config or companion .json next to .tflite
        candidate_path = Path(self._requested_model).expanduser()
        if candidate_path.exists():
            if candidate_path.suffix.lower() == ".json":
                self._mww = MicroWakeWord.from_config(candidate_path)
                self._active_label = candidate_path.stem
                return
            if candidate_path.suffix.lower() == ".tflite":
                companion_json = candidate_path.with_suffix(".json")
                if companion_json.exists():
                    self._mww = MicroWakeWord.from_config(companion_json)
                    self._active_label = candidate_path.stem
                    return
                self._mww = MicroWakeWord(
                    id=candidate_path.stem,
                    wake_word=candidate_path.stem,
                    tflite_model=candidate_path,
                    probability_cutoff=0.85,
                    sliding_window_size=5,
                )
                self._active_label = candidate_path.stem
                return

        normalized = self._requested_model.lower().replace("-", "_").replace(" ", "_")

        # 3. Check local simulator/models/<name>.json (e.g. simulator/models/fossdot.json)
        local_json = LOCAL_MODELS_DIR / f"{normalized}.json"
        if local_json.exists():
            self._mww = MicroWakeWord.from_config(local_json)
            self._active_label = normalized
            return

        # 4. Built-in pymicro-wakeword models
        builtin_map = {m.name.lower(): m for m in Model}
        for val in Model:
            if isinstance(val.value, str):
                builtin_map[val.value.lower()] = val

        if normalized in ("fossdot", "ehi_fossdot", "hey_fossdot"):
            fallback_key = DEFAULT_WAKEWORD_MODEL
            print(
                f"[wakeword] Modello custom '{self._requested_model}' non trovato in "
                f"{local_json}; fallback automatico sul modello pre-addestrato '{fallback_key}'."
            )
            normalized = fallback_key

        target_enum = builtin_map.get(normalized)
        if target_enum is None:
            fallback_enum = builtin_map.get(DEFAULT_WAKEWORD_MODEL) or next(iter(Model))
            print(
                f"[wakeword] Modello '{self._requested_model}' non riconosciuto; "
                f"uso '{fallback_enum.name.lower()}'."
            )
            target_enum = fallback_enum

        self._mww = MicroWakeWord.from_builtin(target_enum)
        self._active_label = target_enum.name.lower()

    def reset(self) -> None:
        """Clear buffered audio and reset streaming feature extractor state."""
        self._buffer.clear()
        if self._features is not None and hasattr(self._features, "reset"):
            try:
                self._features.reset()
            except Exception:
                pass
        if self._mww is not None and hasattr(self._mww, "reset"):
            try:
                self._mww.reset()
            except Exception:
                pass

    def process_pcm16k(self, pcm_bytes: bytes) -> bool:
        """Feed 16 kHz 16-bit mono PCM bytes; return True when wake word triggers."""
        if not self.enabled or not pcm_bytes:
            return False

        self._buffer.extend(pcm_bytes)
        triggered = False
        offset = 0
        total = len(self._buffer)

        while offset + SLICE_10MS_BYTES <= total:
            chunk_10ms = bytes(self._buffer[offset : offset + SLICE_10MS_BYTES])
            offset += SLICE_10MS_BYTES
            for features in self._features.process_streaming(chunk_10ms):
                if self._mww.process_streaming(features):
                    now = time.monotonic()
                    if now - self._last_trigger_ts >= self._cooldown_sec:
                        self._last_trigger_ts = now
                        triggered = True

        if offset > 0:
            del self._buffer[:offset]

        if triggered:
            self.reset()
        return triggered
