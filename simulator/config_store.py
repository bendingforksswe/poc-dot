"""Per-host local configuration storage for the FossDot PC simulator."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

DeviceSpec = int | str | None

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / ".device_config.json"
DEFAULT_WAKEWORD_MODEL = "hey_jarvis"


def parse_device_spec(raw: int | str | None) -> DeviceSpec:
    """Normalize a device identifier from CLI, env, UI, or JSON."""
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw
    cleaned = str(raw).strip()
    if not cleaned or cleaned.lower() in ("default", "system", "auto", "predefinito"):
        return None
    if cleaned.isdigit() or (cleaned.startswith("-") and cleaned[1:].isdigit()):
        val = int(cleaned)
        return val if val >= 0 else None
    return cleaned


@dataclass
class SimulatorConfig:
    """Resolved simulator audio and wake word settings for the local host."""

    input_device: DeviceSpec = None
    output_device: DeviceSpec = None
    wakeword_model: str = DEFAULT_WAKEWORD_MODEL
    wakeword_config: str | None = None


def load_saved_config(path: Path = DEFAULT_CONFIG_PATH) -> dict:
    """Read local JSON config if present; return empty dict on missing or corrupt file."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_local_devices(
    input_device: DeviceSpec,
    output_device: DeviceSpec,
    path: Path = DEFAULT_CONFIG_PATH,
) -> None:
    """Atomically persist host input/output device choice in a git-ignored JSON file."""
    data = load_saved_config(path)
    data["input_device"] = input_device
    data["output_device"] = output_device
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".device_cfg_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp_name, path)
    except OSError:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass


def resolve_config(
    cli_input_device: str | None = None,
    cli_output_device: str | None = None,
    cli_wakeword_model: str | None = None,
    cli_wakeword_config: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    environ: dict[str, str] | None = None,
) -> SimulatorConfig:
    """Resolve settings with priority: CLI > Environment > Local JSON > Defaults."""
    env = os.environ if environ is None else environ
    saved = load_saved_config(config_path)

    if cli_input_device is not None:
        in_dev = parse_device_spec(cli_input_device)
    elif "SIM_INPUT_DEVICE" in env and env["SIM_INPUT_DEVICE"].strip():
        in_dev = parse_device_spec(env["SIM_INPUT_DEVICE"])
    else:
        in_dev = parse_device_spec(saved.get("input_device"))

    if cli_output_device is not None:
        out_dev = parse_device_spec(cli_output_device)
    elif "SIM_OUTPUT_DEVICE" in env and env["SIM_OUTPUT_DEVICE"].strip():
        out_dev = parse_device_spec(env["SIM_OUTPUT_DEVICE"])
    else:
        out_dev = parse_device_spec(saved.get("output_device"))

    if cli_wakeword_model is not None:
        ww_model = cli_wakeword_model.strip() or DEFAULT_WAKEWORD_MODEL
    elif "SIM_WAKEWORD_MODEL" in env and env["SIM_WAKEWORD_MODEL"].strip():
        ww_model = env["SIM_WAKEWORD_MODEL"].strip()
    else:
        ww_model = str(saved.get("wakeword_model") or DEFAULT_WAKEWORD_MODEL).strip()

    if cli_wakeword_config is not None:
        ww_cfg = cli_wakeword_config.strip() or None
    elif "SIM_WAKEWORD_CONFIG" in env and env["SIM_WAKEWORD_CONFIG"].strip():
        ww_cfg = env["SIM_WAKEWORD_CONFIG"].strip()
    else:
        raw_cfg = saved.get("wakeword_config")
        ww_cfg = str(raw_cfg).strip() if raw_cfg else None

    return SimulatorConfig(
        input_device=in_dev,
        output_device=out_dev,
        wakeword_model=ww_model,
        wakeword_config=ww_cfg,
    )
