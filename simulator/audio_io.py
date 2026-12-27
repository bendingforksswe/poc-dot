"""Cross-platform microphone capture, WAV playback, and PCM resampling helpers."""

from __future__ import annotations

import io
import math
import struct
import threading
import wave
from collections.abc import Callable
from dataclasses import dataclass

from config_store import DeviceSpec

TARGET_RATE = 16000
MIC_FRAME_SAMPLES_16K = 320  # 20 ms at 16 kHz (exact multiple of 10 ms microWakeWord slice)
PLAYBACK_BLOCK_MS = 20


@dataclass(frozen=True)
class AudioDeviceInfo:
    """Host audio device entry suitable for CLI and GUI selectors."""

    index: int
    name: str
    max_input_channels: int
    max_output_channels: int
    default_samplerate: int
    is_default_input: bool = False
    is_default_output: bool = False

    def label(self, kind: str) -> str:
        is_def = self.is_default_input if kind == "input" else self.is_default_output
        suffix = " (predefinito)" if is_def else ""
        return f"[{self.index}] {self.name}{suffix}"


def _import_sounddevice():
    try:
        import sounddevice as sd

        return sd
    except Exception as exc:  # pragma: no cover - depends on system PortAudio
        raise RuntimeError(
            "Libreria audio 'sounddevice' (PortAudio) non disponibile. "
            "Installa le dipendenze con 'pip install -r simulator/requirements.txt' "
            "(su Linux potrebbe servire anche 'sudo apt install libportaudio2')."
        ) from exc


def resample_mono_i16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linearly resample 16-bit signed mono PCM bytes from src_rate to dst_rate."""
    if src_rate == dst_rate or not pcm_bytes:
        return pcm_bytes

    n_src = len(pcm_bytes) // 2
    if n_src == 0:
        return b""

    try:
        import numpy as np

        samples = np.frombuffer(pcm_bytes[: n_src * 2], dtype="<i2").astype(np.float32)
        n_dst = max(1, int(round(n_src * dst_rate / src_rate)))
        if n_src == 1:
            out = np.repeat(samples, n_dst)
        else:
            x_old = np.linspace(0.0, 1.0, num=n_src, endpoint=True)
            x_new = np.linspace(0.0, 1.0, num=n_dst, endpoint=True)
            out = np.interp(x_new, x_old, samples)
        clipped = np.clip(np.rint(out), -32768, 32767).astype("<i2")
        return clipped.tobytes()
    except ImportError:
        samples_t = struct.unpack(f"<{n_src}h", pcm_bytes[: n_src * 2])
        n_dst = max(1, int(n_src * dst_rate / src_rate))
        out_list = []
        ratio = src_rate / dst_rate
        for i in range(n_dst):
            pos = i * ratio
            idx = int(pos)
            frac = pos - idx
            s0 = samples_t[idx]
            s1 = samples_t[min(idx + 1, n_src - 1)]
            val = int(s0 + (s1 - s0) * frac)
            out_list.append(max(-32768, min(32767, val)))
        return struct.pack(f"<{len(out_list)}h", *out_list)


def mono_to_stereo_i16(pcm_mono: bytes) -> bytes:
    """Duplicate 16-bit signed mono PCM samples into interleaved stereo."""
    if not pcm_mono:
        return b""
    try:
        import numpy as np

        samples = np.frombuffer(pcm_mono, dtype="<i2")
        return np.repeat(samples, 2).tobytes()
    except ImportError:
        n_samples = len(pcm_mono) // 2
        vals = struct.unpack(f"<{n_samples}h", pcm_mono[: n_samples * 2])
        stereo = []
        for s in vals:
            stereo.append(s)
            stereo.append(s)
        return struct.pack(f"<{len(stereo)}h", *stereo)


def decode_wav_mono_i16(wav_bytes: bytes) -> tuple[bytes, int]:
    """Decode WAV bytes into 16-bit signed mono PCM and return (pcm_bytes, sample_rate)."""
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

    return raw, rate


def wav_to_pcm16k(wav_bytes: bytes) -> bytes:
    """Decode WAV bytes and convert to 16 kHz 16-bit mono PCM."""
    raw, rate = decode_wav_mono_i16(wav_bytes)
    return resample_mono_i16(raw, rate, TARGET_RATE)


def compute_rms_level(pcm_i16: bytes) -> float:
    """Compute normalized perceptual amplitude [0.0, 1.0] for interactive LED animation."""
    n_samples = len(pcm_i16) // 2
    if n_samples == 0:
        return 0.0
    try:
        import numpy as np

        arr = np.frombuffer(pcm_i16[: n_samples * 2], dtype="<i2").astype(np.float32)
        rms = float(np.sqrt(np.mean(arr * arr)))
    except ImportError:
        vals = struct.unpack(f"<{n_samples}h", pcm_i16[: n_samples * 2])
        rms = math.sqrt(sum(v * v for v in vals) / n_samples)

    if rms < 120.0:
        return 0.0
    norm = min(1.0, rms / 7500.0)
    return min(1.0, norm**0.65)


def list_audio_devices() -> list[AudioDeviceInfo]:
    """Query host audio devices via PortAudio."""
    sd = _import_sounddevice()
    raw_devices = sd.query_devices()
    try:
        def_in, def_out = sd.default.device
    except Exception:
        def_in, def_out = -1, -1

    result: list[AudioDeviceInfo] = []
    for idx, dev in enumerate(raw_devices):
        result.append(
            AudioDeviceInfo(
                index=idx,
                name=str(dev.get("name", f"Device {idx}")),
                max_input_channels=int(dev.get("max_input_channels", 0)),
                max_output_channels=int(dev.get("max_output_channels", 0)),
                default_samplerate=int(round(float(dev.get("default_samplerate", TARGET_RATE)))),
                is_default_input=(idx == def_in),
                is_default_output=(idx == def_out),
            )
        )
    return result


def resolve_device_index(
    spec: DeviceSpec,
    kind: str,
    devices: list[AudioDeviceInfo] | None = None,
) -> int | None:
    """Resolve an int index or name substring into a valid PortAudio device index."""
    if spec is None:
        return None

    devs = list_audio_devices() if devices is None else devices
    capable = [
        d
        for d in devs
        if (d.max_input_channels > 0 if kind == "input" else d.max_output_channels > 0)
    ]

    if isinstance(spec, int):
        for d in capable:
            if d.index == spec:
                return d.index
        print(f"[audio] Dispositivo {kind} indice {spec} non trovato; uso predefinito di sistema.")
        return None

    needle = str(spec).strip().lower()
    if not needle:
        return None

    for d in capable:
        if d.name.lower() == needle:
            return d.index
    for d in capable:
        if needle in d.name.lower():
            return d.index

    print(f"[audio] Dispositivo {kind} '{spec}' non trovato; uso predefinito di sistema.")
    return None


class MicStream:
    """Continuous 16 kHz mono PCM microphone capture with automatic sample-rate fallback."""

    def __init__(
        self,
        on_chunk: Callable[[bytes], None],
        device: DeviceSpec = None,
    ) -> None:
        self._on_chunk = on_chunk
        self._device_spec = device
        self._stream = None
        self._lock = threading.Lock()
        self._capture_rate = TARGET_RATE

    @property
    def device_spec(self) -> DeviceSpec:
        return self._device_spec

    def start(self) -> None:
        sd = _import_sounddevice()
        with self._lock:
            self._stop_unlocked()
            devices = list_audio_devices()
            dev_idx = resolve_device_index(self._device_spec, "input", devices)

            rates_to_try = [TARGET_RATE]
            if dev_idx is not None:
                for d in devices:
                    if d.index == dev_idx and d.default_samplerate not in rates_to_try:
                        rates_to_try.append(d.default_samplerate)
            else:
                for d in devices:
                    if d.is_default_input and d.default_samplerate not in rates_to_try:
                        rates_to_try.append(d.default_samplerate)
            for fallback in (48000, 44100):
                if fallback not in rates_to_try:
                    rates_to_try.append(fallback)

            last_err: Exception | None = None
            for rate in rates_to_try:
                blocksize = max(160, int(round(MIC_FRAME_SAMPLES_16K * rate / TARGET_RATE)))
                try:
                    stream = sd.RawInputStream(
                        samplerate=rate,
                        blocksize=blocksize,
                        device=dev_idx,
                        channels=1,
                        dtype="int16",
                        callback=self._make_callback(rate),
                    )
                    stream.start()
                    self._stream = stream
                    self._capture_rate = rate
                    return
                except Exception as err:
                    last_err = err

            raise RuntimeError(f"Impossibile aprire il microfono: {last_err}")

    def _make_callback(self, capture_rate: int):
        def _callback(indata, _frames, _time_info, status):
            if status:
                pass
            raw = bytes(indata)
            if not raw:
                return
            pcm_16k = (
                raw
                if capture_rate == TARGET_RATE
                else resample_mono_i16(raw, capture_rate, TARGET_RATE)
            )
            self._on_chunk(pcm_16k)

        return _callback

    def switch_device(self, new_device: DeviceSpec) -> None:
        self._device_spec = new_device
        self.start()

    def stop(self) -> None:
        with self._lock:
            self._stop_unlocked()

    def _stop_unlocked(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None


class SpeakerPlayer:
    """Interruptible WAV speaker output with real-time RMS level callbacks."""

    def __init__(self, device: DeviceSpec = None) -> None:
        self._device_spec = device
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def device_spec(self) -> DeviceSpec:
        return self._device_spec

    def set_device(self, new_device: DeviceSpec) -> None:
        self._device_spec = new_device

    @property
    def is_playing(self) -> bool:
        t = self._thread
        return t is not None and t.is_alive()

    def stop(self) -> None:
        """Interrupt active playback immediately (within ~20 ms) for barge-in or mute."""
        self._stop_event.set()
        t = self._thread
        if t is not None and t.is_alive() and threading.current_thread() is not t:
            t.join(timeout=0.4)

    def play_wav(
        self,
        wav_bytes: bytes,
        on_level: Callable[[float], None] | None = None,
        on_done: Callable[[bool], None] | None = None,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        """Play WAV bytes asynchronously on the selected output device."""
        with self._lock:
            self.stop()
            self._stop_event.clear()
            thread = threading.Thread(
                target=self._playback_worker,
                args=(wav_bytes, self._device_spec, on_level, on_done, on_log),
                daemon=True,
            )
            self._thread = thread
            thread.start()

    def _playback_worker(
        self,
        wav_bytes: bytes,
        device_spec: DeviceSpec,
        on_level: Callable[[float], None] | None,
        on_done: Callable[[bool], None] | None,
        on_log: Callable[[str], None] | None,
    ) -> None:
        interrupted = False
        try:
            sd = _import_sounddevice()
            pcm_mono, wav_rate = decode_wav_mono_i16(wav_bytes)
            devices = list_audio_devices()
            dev_idx = resolve_device_index(device_spec, "output", devices)

            target_dev: AudioDeviceInfo | None = None
            if dev_idx is not None:
                target_dev = next((d for d in devices if d.index == dev_idx), None)
            else:
                target_dev = next((d for d in devices if d.is_default_output), None)

            rates_to_try: list[int] = []
            if target_dev is not None and target_dev.default_samplerate > 0:
                rates_to_try.append(target_dev.default_samplerate)
            for rate in (wav_rate, 48000, 44100, TARGET_RATE):
                if rate not in rates_to_try:
                    rates_to_try.append(rate)

            ch_candidates = (
                [2, 1]
                if (target_dev is not None and target_dev.max_output_channels >= 2)
                else [1, 2]
            )

            stream = None
            play_rate = wav_rate
            play_channels = 1
            last_err: Exception | None = None
            for rate in rates_to_try:
                for ch in ch_candidates:
                    try:
                        stream = sd.RawOutputStream(
                            samplerate=rate,
                            device=dev_idx,
                            channels=ch,
                            dtype="int16",
                        )
                        stream.start()
                        play_rate = rate
                        play_channels = ch
                        break
                    except Exception as err:
                        last_err = err
                        stream = None
                if stream is not None:
                    break

            if stream is None:
                raise RuntimeError(f"Impossibile aprire l'altoparlante: {last_err}")

            if on_log is not None and target_dev is not None:
                on_log(
                    f"[audio] Riproduzione su '{target_dev.name}' "
                    f"({play_rate} Hz, {play_channels} ch)"
                )

            try:
                play_pcm = (
                    pcm_mono
                    if play_rate == wav_rate
                    else resample_mono_i16(pcm_mono, wav_rate, play_rate)
                )
                block_samples = max(160, int(play_rate * PLAYBACK_BLOCK_MS / 1000))
                block_bytes = block_samples * 2
                for offset in range(0, len(play_pcm), block_bytes):
                    if self._stop_event.is_set():
                        interrupted = True
                        break
                    mono_chunk = play_pcm[offset : offset + block_bytes]
                    if on_level is not None:
                        on_level(compute_rms_level(mono_chunk))
                    out_chunk = mono_to_stereo_i16(mono_chunk) if play_channels == 2 else mono_chunk
                    stream.write(out_chunk)
            finally:
                try:
                    if interrupted:
                        stream.abort()
                    else:
                        stream.stop()
                    stream.close()
                except Exception:
                    pass
        except Exception as err:
            msg = f"[audio] Errore durante la riproduzione audio: {err}"
            if on_log is not None:
                on_log(msg)
            else:
                print(msg)
        finally:
            if on_level is not None:
                on_level(0.0)
            if on_done is not None:
                on_done(interrupted)
