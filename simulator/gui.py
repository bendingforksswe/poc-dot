"""Resizable Tkinter GUI with 6-state simulated LED ring for FossDot PoC."""

from __future__ import annotations

import math
import time
from collections.abc import Callable

from audio_io import AudioDeviceInfo
from config_store import DeviceSpec, parse_device_spec


class LedState:
    """Six visual states of the simulated FossDot LED ring."""

    DISCONNECTED = "disconnected"  # 1. Red blinking
    MUTED = "muted"  # 2. Red solid
    IDLE = "idle"  # 3. Off
    LISTENING = "listening"  # 4. Blue solid
    PROCESSING = "processing"  # 5. Blue fade-in / fade-out
    SPEAKING = "speaking"  # 6. Blue audio-reactive


STATE_LABELS_IT = {
    LedState.DISCONNECTED: "Non connesso (riconnessione...)",
    LedState.MUTED: "Microfono muto",
    LedState.IDLE: "In attesa (Idle)",
    LedState.LISTENING: "In ascolto...",
    LedState.PROCESSING: "Elaborazione domanda...",
    LedState.SPEAKING: "Riproduzione risposta...",
}


def _lerp_channel(a: int, b: int, t: float) -> int:
    t_clamped = max(0.0, min(1.0, t))
    return int(round(a + (b - a) * t_clamped))


def interpolate_hex(color_a: str, color_b: str, t: float) -> str:
    """Linearly interpolate between two '#rrggbb' colors."""
    ca = color_a.lstrip("#")
    cb = color_b.lstrip("#")
    ra, ga, ba = int(ca[0:2], 16), int(ca[2:4], 16), int(ca[4:6], 16)
    rb, gb, bb = int(cb[0:2], 16), int(cb[2:4], 16), int(cb[4:6], 16)
    r = _lerp_channel(ra, rb, t)
    g = _lerp_channel(ga, gb, t)
    b = _lerp_channel(ba, bb, t)
    return f"#{r:02x}{g:02x}{b:02x}"


def resolve_led_state(
    connected: bool,
    muted: bool,
    server_state: str,
    local_playing: bool,
) -> str:
    """Resolve the active LED ring state from connection, mute, server, and speaker flags."""
    if muted:
        return LedState.MUTED
    if not connected:
        return LedState.DISCONNECTED
    if local_playing or server_state == "speaking":
        return LedState.SPEAKING
    if server_state == "processing":
        return LedState.PROCESSING
    if server_state == "listening":
        return LedState.LISTENING
    return LedState.IDLE


def compute_ring_visuals(
    led_state: str,
    elapsed_sec: float,
    rms_level: float = 0.0,
) -> dict:
    """Compute LED ring colors and stroke multipliers for a given state and timestamp."""
    level = max(0.0, min(1.0, rms_level))

    if led_state == LedState.IDLE:
        return {
            "ring_color": "#252a36",
            "glow_color": None,
            "ring_scale": 1.0,
            "glow_scale": 1.0,
            "lit": False,
        }

    if led_state == LedState.DISCONNECTED:
        # Red blinking (~1.5 Hz)
        blink_on = (int(elapsed_sec * 3.0) % 2) == 0
        return {
            "ring_color": "#ef4444" if blink_on else "#2d1a1e",
            "glow_color": "#7f1d1d" if blink_on else None,
            "ring_scale": 1.05 if blink_on else 0.95,
            "glow_scale": 1.45 if blink_on else 1.0,
            "lit": blink_on,
        }

    if led_state == LedState.MUTED:
        return {
            "ring_color": "#dc2626",
            "glow_color": "#5c1515",
            "ring_scale": 1.0,
            "glow_scale": 1.35,
            "lit": True,
        }

    if led_state == LedState.LISTENING:
        return {
            "ring_color": "#3b82f6",
            "glow_color": "#1e3a8a",
            "ring_scale": 1.05,
            "glow_scale": 1.45,
            "lit": True,
        }

    if led_state == LedState.PROCESSING:
        # Smooth sinusoidal fade-in / fade-out breathing blue light
        phase = 0.5 * (1.0 - math.cos(2.0 * math.pi * 0.55 * elapsed_sec))
        ring_col = interpolate_hex("#1d2538", "#60a5fa", phase)
        glow_col = interpolate_hex("#141923", "#1d4ed8", phase) if phase > 0.12 else None
        return {
            "ring_color": ring_col,
            "glow_color": glow_col,
            "ring_scale": 0.92 + 0.22 * phase,
            "glow_scale": 1.20 + 0.45 * phase,
            "lit": phase > 0.15,
        }

    # LedState.SPEAKING: interactive audio-reactive blue ring
    idle_ripple = 0.08 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 2.2 * elapsed_sec))
    intensity = min(1.0, max(idle_ripple, level))
    ring_col = interpolate_hex("#2563eb", "#93c5fd", intensity)
    glow_col = interpolate_hex("#172554", "#3b82f6", intensity)
    return {
        "ring_color": ring_col,
        "glow_color": glow_col,
        "ring_scale": 1.0 + 0.60 * intensity,
        "glow_scale": 1.35 + 1.15 * intensity,
        "lit": True,
    }


class SimulatorWindow:
    """Resizable desktop GUI representing the simulated FossDot smart speaker."""

    BG_MAIN = "#111318"
    BG_PANEL = "#1a1e28"
    BG_PUCK = "#171a22"
    FG_PRIMARY = "#f3f4f6"
    FG_MUTED = "#9ca3af"

    def __init__(
        self,
        on_toggle_mute: Callable[[], None],
        on_action_button: Callable[[], None],
        on_devices_changed: Callable[[DeviceSpec, DeviceSpec], None],
        on_refresh_devices: Callable[[], tuple[list[AudioDeviceInfo], DeviceSpec, DeviceSpec]],
        on_close: Callable[[], None],
        wakeword_label: str,
        ws_url: str,
    ) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._tk = tk
        self._ttk = ttk
        self._on_toggle_mute = on_toggle_mute
        self._on_action_button = on_action_button
        self._on_devices_changed = on_devices_changed
        self._on_refresh_devices = on_refresh_devices
        self._on_close = on_close

        self._start_ts = time.monotonic()
        self._connected = False
        self._muted = False
        self._server_state = "idle"
        self._local_playing = False
        self._target_rms = 0.0
        self._smooth_rms = 0.0
        self._details_visible = True
        self._input_map: dict[str, DeviceSpec] = {}
        self._output_map: dict[str, DeviceSpec] = {}
        self._closed = False
        self._close_requested = False

        self.root = tk.Tk()
        self.root.title("FossDot — Simulatore Dispositivo")
        self.root.geometry("390x540")
        self.root.minsize(260, 310)
        self.root.configure(bg=self.BG_MAIN)
        self.root.protocol("WM_DELETE_WINDOW", self._handle_close)
        self._last_static_key: tuple | None = None

        self._configure_styles()
        self._build_layout(wakeword_label=wakeword_label, ws_url=ws_url)
        self.refresh_device_lists()
        self._bring_to_front()
        self._schedule_tick()

    def _bring_to_front(self) -> None:
        """Ensure the window appears above Terminal/IDE on macOS at startup."""
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(
                400,
                lambda: not self._closed and self.root.attributes("-topmost", False),
            )
        except Exception:
            pass

    def _configure_styles(self) -> None:
        style = self._ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        style.configure(
            "Sim.TButton",
            background="#262c3a",
            foreground=self.FG_PRIMARY,
            borderwidth=0,
            focusthickness=0,
            padding=(12, 8),
            font=("Helvetica", 11, "bold"),
        )
        style.map(
            "Sim.TButton",
            background=[("active", "#333b4d"), ("disabled", "#1b1f29")],
            foreground=[("disabled", "#5b6270")],
        )

        style.configure(
            "Action.TButton",
            background="#2563eb",
            foreground="#ffffff",
            borderwidth=0,
            focusthickness=0,
            padding=(12, 8),
            font=("Helvetica", 11, "bold"),
        )
        style.map(
            "Action.TButton",
            background=[("active", "#3b82f6"), ("disabled", "#1e293b")],
            foreground=[("disabled", "#64748b")],
        )

        style.configure(
            "MutedOn.TButton",
            background="#dc2626",
            foreground="#ffffff",
            borderwidth=0,
            focusthickness=0,
            padding=(12, 8),
            font=("Helvetica", 11, "bold"),
        )
        style.map(
            "MutedOn.TButton",
            background=[("active", "#ef4444")],
        )

        style.configure(
            "Sim.TCombobox",
            fieldbackground="#232836",
            background="#2d3446",
            foreground=self.FG_PRIMARY,
            arrowcolor=self.FG_PRIMARY,
        )
        style.map(
            "Sim.TCombobox",
            fieldbackground=[("readonly", "#232836")],
            foreground=[("readonly", self.FG_PRIMARY)],
            selectbackground=[("readonly", "#232836")],
            selectforeground=[("readonly", self.FG_PRIMARY)],
        )

    def _build_layout(self, wakeword_label: str, ws_url: str) -> None:
        tk = self._tk
        ttk = self._ttk

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # Header
        header = tk.Frame(self.root, bg=self.BG_MAIN, padx=12, pady=8)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        self._title_lbl = tk.Label(
            header,
            text="FossDot Smart Speaker (Sim)",
            bg=self.BG_MAIN,
            fg=self.FG_PRIMARY,
            font=("Helvetica", 12, "bold"),
            anchor="w",
        )
        self._title_lbl.grid(row=0, column=0, sticky="w")

        self._meta_lbl = tk.Label(
            header,
            text=f"Wake word: {wakeword_label}  •  {ws_url}",
            bg=self.BG_MAIN,
            fg=self.FG_MUTED,
            font=("Helvetica", 9),
            anchor="w",
        )
        self._meta_lbl.grid(row=1, column=0, sticky="ew")

        # Resizable LED ring canvas
        self._canvas = tk.Canvas(
            self.root,
            bg=self.BG_MAIN,
            highlightthickness=0,
            bd=0,
            width=220,
            height=200,
        )
        self._canvas.grid(row=1, column=0, sticky="nsew", padx=8, pady=2)
        self._canvas.bind("<Configure>", lambda _e: self._draw_ring())

        # State badge
        self._state_lbl = tk.Label(
            self.root,
            text=STATE_LABELS_IT[LedState.DISCONNECTED],
            bg=self.BG_MAIN,
            fg=self.FG_PRIMARY,
            font=("Helvetica", 11, "bold"),
            pady=4,
        )
        self._state_lbl.grid(row=2, column=0, sticky="ew")

        # Primary device buttons (Mute + Listen/Interrupt)
        btn_bar = tk.Frame(self.root, bg=self.BG_MAIN, padx=12, pady=6)
        btn_bar.grid(row=3, column=0, sticky="ew")
        btn_bar.columnconfigure(0, weight=1)
        btn_bar.columnconfigure(1, weight=1)

        self._mute_btn = ttk.Button(
            btn_bar,
            text="Muto: OFF",
            style="Sim.TButton",
            command=self._on_toggle_mute,
        )
        self._mute_btn.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self._action_btn = ttk.Button(
            btn_bar,
            text="Ascolta",
            style="Action.TButton",
            command=self._on_action_button,
        )
        self._action_btn.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        # Collapsible toggle for audio selectors + transcript log
        toggle_bar = tk.Frame(self.root, bg=self.BG_MAIN, padx=12, pady=2)
        toggle_bar.grid(row=4, column=0, sticky="ew")
        self._toggle_details_btn = tk.Button(
            toggle_bar,
            text="▾ Audio e conversazione",
            bg=self.BG_MAIN,
            fg=self.FG_MUTED,
            activebackground=self.BG_MAIN,
            activeforeground=self.FG_PRIMARY,
            bd=0,
            highlightthickness=0,
            font=("Helvetica", 9),
            anchor="w",
            command=self._toggle_details,
        )
        self._toggle_details_btn.pack(fill="x")

        # Details panel (device dropdowns + transcript log)
        self._details_frame = tk.Frame(self.root, bg=self.BG_PANEL, padx=10, pady=8)
        self._details_frame.grid(row=5, column=0, sticky="ew", padx=12, pady=(2, 10))
        self._details_frame.columnconfigure(1, weight=1)

        tk.Label(
            self._details_frame,
            text="Mic:",
            bg=self.BG_PANEL,
            fg=self.FG_MUTED,
            font=("Helvetica", 9),
        ).grid(row=0, column=0, sticky="w", pady=2)

        self._in_var = tk.StringVar()
        self._in_combo = ttk.Combobox(
            self._details_frame,
            textvariable=self._in_var,
            state="readonly",
            style="Sim.TCombobox",
        )
        self._in_combo.grid(row=0, column=1, sticky="ew", padx=(6, 4), pady=2)
        self._in_combo.bind("<<ComboboxSelected>>", self._handle_device_combo)

        self._refresh_btn = ttk.Button(
            self._details_frame,
            text="↻",
            width=3,
            style="Sim.TButton",
            command=self.refresh_device_lists,
        )
        self._refresh_btn.grid(row=0, column=2, rowspan=2, sticky="ns", pady=2)

        tk.Label(
            self._details_frame,
            text="Out:",
            bg=self.BG_PANEL,
            fg=self.FG_MUTED,
            font=("Helvetica", 9),
        ).grid(row=1, column=0, sticky="w", pady=2)

        self._out_var = tk.StringVar()
        self._out_combo = ttk.Combobox(
            self._details_frame,
            textvariable=self._out_var,
            state="readonly",
            style="Sim.TCombobox",
        )
        self._out_combo.grid(row=1, column=1, sticky="ew", padx=(6, 4), pady=2)
        self._out_combo.bind("<<ComboboxSelected>>", self._handle_device_combo)

        self._log_text = tk.Text(
            self._details_frame,
            height=5,
            bg="#13161e",
            fg=self.FG_PRIMARY,
            insertbackground=self.FG_PRIMARY,
            relief="flat",
            wrap="word",
            font=("Helvetica", 9),
            state="disabled",
            padx=6,
            pady=4,
        )
        self._log_text.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))

    def _toggle_details(self) -> None:
        self._details_visible = not self._details_visible
        if self._details_visible:
            self._details_frame.grid()
            self._toggle_details_btn.configure(text="▾ Audio e conversazione")
        else:
            self._details_frame.grid_remove()
            self._toggle_details_btn.configure(text="▸ Audio e conversazione")

    def refresh_device_lists(self) -> None:
        """Populate microphone and speaker dropdowns from current PortAudio devices."""
        devices, cur_in, cur_out = self._on_refresh_devices()
        default_label = "Predefinito di sistema"

        in_choices = [default_label]
        out_choices = [default_label]
        self._input_map = {default_label: None}
        self._output_map = {default_label: None}

        selected_in = default_label
        selected_out = default_label

        for dev in devices:
            if dev.max_input_channels > 0:
                lbl = dev.label("input")
                in_choices.append(lbl)
                self._input_map[lbl] = dev.name
                if self._matches_spec(dev, cur_in):
                    selected_in = lbl
            if dev.max_output_channels > 0:
                lbl = dev.label("output")
                out_choices.append(lbl)
                self._output_map[lbl] = dev.name
                if self._matches_spec(dev, cur_out):
                    selected_out = lbl

        self._in_combo["values"] = in_choices
        self._out_combo["values"] = out_choices
        self._in_var.set(selected_in)
        self._out_var.set(selected_out)

    @staticmethod
    def _matches_spec(dev: AudioDeviceInfo, spec: DeviceSpec) -> bool:
        norm = parse_device_spec(spec)
        if norm is None:
            return False
        if isinstance(norm, int):
            return dev.index == norm
        return norm.lower() in dev.name.lower()

    def _handle_device_combo(self, _event=None) -> None:
        in_spec = self._input_map.get(self._in_var.get())
        out_spec = self._output_map.get(self._out_var.get())
        self._on_devices_changed(in_spec, out_spec)

    def update_state(
        self,
        connected: bool | None = None,
        muted: bool | None = None,
        server_state: str | None = None,
        local_playing: bool | None = None,
    ) -> None:
        """Thread-safe state update entrypoint."""
        if self._closed:
            return

        def _apply() -> None:
            if self._closed:
                return
            if connected is not None:
                self._connected = connected
            if muted is not None:
                self._muted = muted
            if server_state is not None:
                self._server_state = server_state
            if local_playing is not None:
                self._local_playing = local_playing
                if not local_playing:
                    self._target_rms = 0.0
            self._sync_controls()

        self.root.after(0, _apply)

    def update_rms_level(self, level: float) -> None:
        """Thread-safe audio amplitude update during TTS playback."""
        self._target_rms = max(0.0, min(1.0, level))

    def append_log(self, line: str) -> None:
        """Thread-safe append to the compact conversation log."""
        if self._closed:
            return

        def _write() -> None:
            if self._closed:
                return
            self._log_text.configure(state="normal")
            self._log_text.insert("end", line.rstrip() + "\n")
            self._log_text.see("end")
            self._log_text.configure(state="disabled")

        self.root.after(0, _write)

    def _sync_controls(self) -> None:
        led_state = resolve_led_state(
            connected=self._connected,
            muted=self._muted,
            server_state=self._server_state,
            local_playing=self._local_playing,
        )
        self._state_lbl.configure(text=STATE_LABELS_IT.get(led_state, led_state))

        if self._muted:
            self._mute_btn.configure(text="Muto: ON", style="MutedOn.TButton")
        else:
            self._mute_btn.configure(text="Muto: OFF", style="Sim.TButton")

        if not self._connected or self._muted:
            self._action_btn.configure(text="Ascolta", state="disabled")
        elif led_state == LedState.LISTENING:
            self._action_btn.configure(text="Fine parlato", state="normal")
        elif led_state in (LedState.PROCESSING, LedState.SPEAKING):
            self._action_btn.configure(text="Interrompi", state="normal")
        else:
            self._action_btn.configure(text="Ascolta", state="normal")

    def _schedule_tick(self) -> None:
        if self._closed:
            return
        if self._close_requested:
            self._handle_close()
            return
        # Smooth RMS attack/decay for natural LED ring animation at ~30 FPS
        alpha = 0.45 if self._target_rms > self._smooth_rms else 0.22
        self._smooth_rms += alpha * (self._target_rms - self._smooth_rms)

        led_state = resolve_led_state(
            connected=self._connected,
            muted=self._muted,
            server_state=self._server_state,
            local_playing=self._local_playing,
        )
        is_animated = led_state in (
            LedState.DISCONNECTED,
            LedState.PROCESSING,
            LedState.SPEAKING,
        )
        size_key = (self._canvas.winfo_width(), self._canvas.winfo_height())
        static_key = (led_state, size_key)
        if is_animated or static_key != self._last_static_key:
            self._last_static_key = None if is_animated else static_key
            self._draw_ring()
        self.root.after(33, self._schedule_tick)

    def request_close(self) -> None:
        """Signal-safe close request handled on the next Tkinter tick."""
        self._close_requested = True

    def _draw_ring(self) -> None:
        if self._closed:
            return
        c = self._canvas
        w = max(80, c.winfo_width())
        h = max(80, c.winfo_height())
        c.delete("all")

        cx = w / 2.0
        cy = h / 2.0
        diameter = min(w, h) * 0.78
        radius = max(28.0, diameter / 2.0)
        base_stroke = max(5.0, radius * 0.14)

        led_state = resolve_led_state(
            connected=self._connected,
            muted=self._muted,
            server_state=self._server_state,
            local_playing=self._local_playing,
        )
        vis = compute_ring_visuals(
            led_state=led_state,
            elapsed_sec=time.monotonic() - self._start_ts,
            rms_level=self._smooth_rms,
        )

        # Outer speaker chassis circle
        chassis_r = radius * 1.12
        c.create_oval(
            cx - chassis_r,
            cy - chassis_r,
            cx + chassis_r,
            cy + chassis_r,
            fill=self.BG_PUCK,
            outline="#262b38",
            width=2,
        )

        # Optional outer LED halo glow
        if vis["glow_color"]:
            glow_w = base_stroke * vis["glow_scale"]
            c.create_oval(
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
                outline=vis["glow_color"],
                width=glow_w,
            )

        # Main 12-LED style continuous diffuser ring
        ring_w = base_stroke * vis["ring_scale"]
        c.create_oval(
            cx - radius,
            cy - radius,
            cx + radius,
            cy + radius,
            outline=vis["ring_color"],
            width=ring_w,
        )

        # Inner top surface
        inner_r = max(12.0, radius - base_stroke * 0.95)
        c.create_oval(
            cx - inner_r,
            cy - inner_r,
            cx + inner_r,
            cy + inner_r,
            fill="#141720",
            outline="#202532",
            width=1,
        )

    def _handle_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._on_close()
        finally:
            try:
                self.root.destroy()
            except Exception:
                pass

    def run(self) -> None:
        """Start the Tkinter event loop on the main thread."""
        self._sync_controls()
        self.root.mainloop()
