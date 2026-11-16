"""Rex: a background voice assistant with local wake detection and Codex tools.

Run ``python app.py`` after copying ``.env.example`` to ``.env``.  Rex captures
the microphone locally at 16 kHz, keeps a 1.2-second circular pre-roll, and sends
only an activated spoken turn to the OpenAI VoicePipeline.
"""

from __future__ import annotations

import asyncio
import logging
import queue
import signal
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

import numpy as np
import sounddevice as sd

from benchmark import BenchmarkStore
from codex_tools import run_codex_task
from config import (
    ACTIVATION_CHIME_SECONDS,
    PRE_ROLL_SECONDS,
    TTS_SAMPLE_RATE,
    WAKE_SAMPLE_RATE,
    ConfigurationError,
    Settings,
    configure_logging,
    load_settings,
)
from os_tools import open_application, open_website, run_safe_system_action


LOGGER = configure_logging()


class RexState(str, Enum):
    """User-visible runtime states."""

    IDLE = "Idle"
    LISTENING = "Listening"
    PROCESSING = "Processing"
    SPEAKING = "Speaking"


@dataclass(slots=True)
class PorcupineWakeDetector:
    """Local Picovoice wake detector with the model selected by configuration."""

    engine: Any

    @classmethod
    def create(cls, settings: Settings) -> "PorcupineWakeDetector":
        """Create a detector only after configuration has established it is ready."""
        import pvporcupine

        engine = pvporcupine.create(
            access_key=settings.picovoice_access_key,
            keyword_paths=[str(settings.wake_word_model)],
        )
        return cls(engine)

    @property
    def frame_length(self) -> int:
        """Return the strict PCM frame length required by Porcupine."""
        return int(self.engine.frame_length)

    def detected(self, frame: np.ndarray) -> bool:
        """Return true when the local engine recognizes the custom keyword."""
        return self.engine.process(frame.astype(np.int16, copy=False)) >= 0

    def close(self) -> None:
        """Release Porcupine native resources."""
        self.engine.delete()


class HotkeyWakeDetector:
    """First-launch fallback that activates Rex with Ctrl+Space instead of a model."""

    frame_length = 512

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._triggered = asyncio.Event()
        self._loop = loop
        self._listener: Any | None = None

    def start(self) -> None:
        """Register the global Ctrl+Space shortcut without creating a visible window."""
        try:
            from pynput import keyboard
        except ImportError as error:  # pragma: no cover - declared requirement
            raise RuntimeError("pynput is required for the Ctrl+Space fallback.") from error

        def activate() -> None:
            self._loop.call_soon_threadsafe(self._triggered.set)

        self._listener = keyboard.GlobalHotKeys({"<ctrl>+<space>": activate})
        self._listener.start()

    def detected(self, _: np.ndarray) -> bool:
        """Consume exactly one queued hotkey activation."""
        if self._triggered.is_set():
            self._triggered.clear()
            return True
        return False

    def close(self) -> None:
        """Stop the fallback key listener."""
        if self._listener is not None:
            self._listener.stop()


def resample_pcm16(samples: np.ndarray, input_rate: int, output_rate: int) -> np.ndarray:
    """Resample mono PCM16 with linear interpolation, preserving every endpoint."""
    source = np.asarray(samples, dtype=np.int16).reshape(-1)
    if not len(source) or input_rate == output_rate:
        return source.copy()
    output_length = max(1, round(len(source) * output_rate / input_rate))
    positions = np.linspace(0, len(source) - 1, output_length)
    result = np.interp(positions, np.arange(len(source)), source.astype(np.float32))
    return np.clip(result, -32768, 32767).astype(np.int16)


def activation_chime() -> np.ndarray:
    """Generate a short in-memory activation chime at the TTS playback rate."""
    size = int(TTS_SAMPLE_RATE * ACTIVATION_CHIME_SECONDS)
    moments = np.arange(size, dtype=np.float32) / TTS_SAMPLE_RATE
    envelope = np.linspace(1.0, 0.0, size, dtype=np.float32)
    waveform = 0.18 * envelope * np.sin(2 * np.pi * 880 * moments)
    return (waveform * np.iinfo(np.int16).max).astype(np.int16)


class TrayController:
    """Optional pystray status icon kept separate from all audio logic."""

    COLORS = {
        RexState.IDLE: "#4caf50",
        RexState.LISTENING: "#03a9f4",
        RexState.PROCESSING: "#ff9800",
        RexState.SPEAKING: "#9c27b0",
    }

    def __init__(self, request_stop: Callable[[], None]) -> None:
        self._request_stop = request_stop
        self._icon: Any | None = None

    def _image(self, state: RexState) -> Any:
        """Build a compact colored status icon using Pillow."""
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((5, 5, 59, 59), fill="#1f2937")
        draw.ellipse((12, 12, 52, 52), fill=self.COLORS[state])
        draw.rectangle((29, 19, 35, 42), fill="white")
        draw.ellipse((24, 17, 40, 34), outline="white", width=3)
        return image

    def start(self) -> None:
        """Start the non-blocking system tray icon if pystray is available."""
        try:
            import pystray
        except ImportError:
            LOGGER.warning("pystray is unavailable; Rex will run without a tray icon.")
            return

        def quit_rex(_: Any, __: Any) -> None:
            self._request_stop()

        self._icon = pystray.Icon(
            "RexAssistant",
            self._image(RexState.IDLE),
            "Rex — Idle",
            menu=pystray.Menu(pystray.MenuItem("Quit Rex", quit_rex)),
        )
        self._icon.run_detached()

    def set_state(self, state: RexState) -> None:
        """Reflect the current state in the icon and accessible tooltip."""
        if self._icon is not None:
            self._icon.icon = self._image(state)
            self._icon.title = f"Rex — {state.value}"

    def stop(self) -> None:
        """Remove the tray icon during orderly shutdown."""
        if self._icon is not None:
            self._icon.stop()


class RexAssistant:
    """Own background microphone capture, voice pipeline, and tray lifecycle."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.state = RexState.IDLE
        self._stop = asyncio.Event()
        self._paused_for_playback = threading.Event()
        self._audio_frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=128)
        self._tray = TrayController(self.request_stop)
        self._metrics = BenchmarkStore()
        self._wake_detector: PorcupineWakeDetector | HotkeyWakeDetector | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def request_stop(self) -> None:
        """Request shutdown from the tray thread or an OS signal handler."""
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._stop.set)

    def _set_state(self, state: RexState) -> None:
        self.state = state
        self._tray.set_state(state)
        LOGGER.info("Rex state: %s", state.value)

    def _audio_callback(self, indata: np.ndarray, _: int, __: Any, status: sd.CallbackFlags) -> None:
        """Copy tiny PCM frames from the sounddevice thread into a bounded queue."""
        if status:
            LOGGER.warning("Microphone callback status: %s", status)
        if self._paused_for_playback.is_set():
            return
        frame = np.asarray(indata[:, 0], dtype=np.int16).copy()
        try:
            self._audio_frames.put_nowait(frame)
        except queue.Full:
            try:
                self._audio_frames.get_nowait()
                self._audio_frames.put_nowait(frame)
            except queue.Empty:
                pass

    async def _next_frame(self) -> np.ndarray:
        """Read the next mic frame without blocking the asyncio event loop."""
        return await asyncio.to_thread(self._audio_frames.get, True, 0.25)

    def _build_pipeline(self) -> Any:
        """Create Rex's concise voice agent and the official VoicePipeline."""
        self.settings.require_openai_api_key()
        from agents import Agent
        from agents.voice import SingleAgentVoiceWorkflow, VoicePipeline

        instructions = """You are Rex, a concise desktop voice assistant and coding aide.
Speak in one or two sentences unless the user requests detail. Never read code
blocks aloud unless explicitly asked. If a request may take time, acknowledge it
briefly before calling the Codex tool. Use the desktop tools for approved local
actions. The wake phrase is not part of the user's request; ignore it. If a tool
returns SAFETY_HOLD, read the exact risky action aloud and ask for explicit verbal
confirmation. Re-invoke the same tool with confirmed=true only after the user has
clearly confirmed it."""
        agent = Agent(
            name="Rex",
            instructions=instructions,
            model=self.settings.voice_model,
            tools=[open_application, open_website, run_safe_system_action, run_codex_task],
        )
        return VoicePipeline(workflow=SingleAgentVoiceWorkflow(agent))

    async def _play_audio(
        self,
        audio: np.ndarray,
        sample_rate: int = TTS_SAMPLE_RATE,
        *,
        mute_microphone: bool = True,
    ) -> None:
        """Play PCM off the event loop while muting microphone ingestion."""
        if audio.size == 0:
            return
        if mute_microphone:
            self._paused_for_playback.set()
        try:
            await asyncio.to_thread(sd.play, audio, sample_rate, blocking=True)
        finally:
            if mute_microphone:
                self._paused_for_playback.clear()

    async def _run_activated_turn(self, pre_roll: list[np.ndarray]) -> None:
        """Stream retained and live audio until VoicePipeline reports turn completion."""
        from agents.voice import StreamedAudioInput

        started = time.perf_counter()
        self._set_state(RexState.LISTENING)
        # The chime is not TTS and must not pause capture: queued microphone
        # frames bridge the short sound so a one-breath command is retained.
        await self._play_audio(activation_chime(), mute_microphone=False)
        audio_input = StreamedAudioInput()
        pipeline = self._build_pipeline()
        result = await pipeline.run(audio_input)
        self._metrics.record_latency("wake_to_stream", (time.perf_counter() - started) * 1000)
        for frame in pre_roll:
            await audio_input.add_audio(resample_pcm16(frame, WAKE_SAMPLE_RATE, TTS_SAMPLE_RATE))

        turn_finished = asyncio.Event()
        playback_started = asyncio.Event()
        stt_started_at = time.perf_counter()

        async def consume_output() -> None:
            """Consume all voice events; lifecycle events delimit one assistant turn."""
            nonlocal stt_started_at
            try:
                async for event in result.stream():
                    if event.type == "voice_stream_event_lifecycle":
                        event_name = getattr(event, "event", "")
                        if event_name == "turn_started":
                            self._set_state(RexState.PROCESSING)
                            self._metrics.record_latency("stt", (time.perf_counter() - stt_started_at) * 1000)
                        elif event_name == "turn_ended":
                            turn_finished.set()
                    elif event.type == "voice_stream_event_audio":
                        if not playback_started.is_set():
                            playback_started.set()
                            self._set_state(RexState.SPEAKING)
                            self._metrics.record_latency("tts_first_audio", (time.perf_counter() - stt_started_at) * 1000)
                        await self._play_audio(np.asarray(event.data, dtype=np.int16))
                    elif event.type == "voice_stream_event_error":
                        LOGGER.error("Voice pipeline error: %s", getattr(event, "error", event))
            except Exception:
                LOGGER.exception("Voice pipeline stream failed")
                turn_finished.set()

        consumer = asyncio.create_task(consume_output(), name="rex-voice-output")
        input_closed = False
        try:
            while not turn_finished.is_set() and not self._stop.is_set():
                if playback_started.is_set():
                    # Output playback is now active; do not let Rex hear itself.
                    break
                try:
                    frame = await self._next_frame()
                except queue.Empty:
                    continue
                await audio_input.add_audio(resample_pcm16(frame, WAKE_SAMPLE_RATE, TTS_SAMPLE_RATE))
            if self._stop.is_set() and not turn_finished.is_set():
                await audio_input.add_audio(None)
                input_closed = True
            else:
                await turn_finished.wait()
        finally:
            if not input_closed:
                await audio_input.add_audio(None)
            await consumer
            self._set_state(RexState.IDLE)

    def _choose_detector(self, loop: asyncio.AbstractEventLoop) -> PorcupineWakeDetector | HotkeyWakeDetector:
        """Use the custom local model when ready, otherwise enable Ctrl+Space."""
        if self.settings.porcupine_ready:
            try:
                detector = PorcupineWakeDetector.create(self.settings)
                LOGGER.info("Using local Porcupine Hey Rex wake-word model")
                return detector
            except Exception:
                LOGGER.exception("Porcupine initialization failed; using hotkey fallback")
        LOGGER.warning("Wake model not configured. Use Ctrl+Space to activate Rex.")
        detector = HotkeyWakeDetector(loop)
        detector.start()
        return detector

    async def run(self) -> None:
        """Run the silent background daemon until Quit Rex or an OS signal arrives."""
        loop = asyncio.get_running_loop()
        self._loop = loop
        self._wake_detector = self._choose_detector(loop)
        frame_length = self._wake_detector.frame_length
        ring = deque[np.ndarray](maxlen=max(1, round(PRE_ROLL_SECONDS * WAKE_SAMPLE_RATE / frame_length)))
        self._tray.start()
        try:
            with sd.InputStream(
                samplerate=WAKE_SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=frame_length,
                callback=self._audio_callback,
            ):
                self._set_state(RexState.IDLE)
                while not self._stop.is_set():
                    try:
                        frame = await self._next_frame()
                    except queue.Empty:
                        continue
                    ring.append(frame)
                    if self._wake_detector.detected(frame):
                        LOGGER.info("Rex activated")
                        await self._run_activated_turn(list(ring))
                        ring.clear()
        finally:
            if self._wake_detector is not None:
                self._wake_detector.close()
            self._tray.stop()
            self._set_state(RexState.IDLE)


def main() -> None:
    """Configure headless logging, signals, and the assistant event loop."""
    settings = load_settings()
    configure_logging(settings.log_file)
    try:
        assistant = RexAssistant(settings)
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda *_: assistant.request_stop())
        asyncio.run(assistant.run())
    except ConfigurationError:
        LOGGER.exception("Rex configuration error")
        raise
    except Exception:
        LOGGER.exception("Rex stopped because of an unexpected error")
        raise


if __name__ == "__main__":
    main()
