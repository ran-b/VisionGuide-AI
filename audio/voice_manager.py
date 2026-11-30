"""Offline speech synthesis and tactile audio earcons (beeps) with atomic cooldown."""

import base64
import os
from queue import Empty, Full, Queue
import subprocess
import threading
import time
from typing import Dict, Optional, Tuple


class VoiceManager:
    """Manages spoken announcements and instant audio alert tones without blocking video or UI."""

    def __init__(
        self,
        cooldown_seconds: float = 4.0,
        enabled: bool = True,
        voice: str = "en",
        rate: int = 160,
    ) -> None:
        self.cooldown_seconds: float = cooldown_seconds
        self.enabled: bool = enabled
        self.voice: str = voice
        self.rate: int = rate

        self.last_spoken: Dict[str, float] = {}
        self.last_spoken_text: str = "No announcements yet."
        self.cooldown_lock: threading.Lock = threading.Lock()
        self.speech_queue: Queue = Queue(maxsize=1)
        self.worker_thread: Optional[threading.Thread] = None
        self.stop_event: threading.Event = threading.Event()
        self._last_tone_time: float = 0.0

    def start(self) -> None:
        """Starts the background audio worker thread."""
        if self.worker_thread is not None and self.worker_thread.is_alive():
            return
        self.stop_event.clear()
        self.worker_thread = threading.Thread(
            target=self._worker_loop,
            name="VoiceWorkerThread",
            daemon=True,
        )
        self.worker_thread.start()

    def stop(self) -> None:
        """Cleanly stops the audio worker thread."""
        self.stop_event.set()
        try:
            self.speech_queue.get_nowait()
        except Empty:
            pass
        try:
            self.speech_queue.put_nowait(None)
        except Full:
            pass

        if self.worker_thread is not None and self.worker_thread.is_alive():
            self.worker_thread.join(timeout=1.5)
        self.worker_thread = None

    def set_enabled(self, enabled: bool) -> None:
        """Immediately enables or mutes voice guidance."""
        self.enabled = bool(enabled)
        if not self.enabled:
            try:
                self.speech_queue.get_nowait()
            except Empty:
                pass

    def play_alert_tone(self, urgency: str = "caution") -> None:
        """Plays an immediate non-blocking audio earcon (beep) before speech finishes."""
        if not self.enabled:
            return
        now = time.monotonic()
        if (now - self._last_tone_time) < 1.2:
            return
        self._last_tone_time = now

        def _tone_worker() -> None:
            if os.name == "nt":
                try:
                    import winsound

                    if urgency == "danger":
                        winsound.Beep(1200, 140)
                        winsound.Beep(1400, 160)
                    elif urgency == "clear":
                        winsound.Beep(650, 100)
                        winsound.Beep(900, 120)
                    elif urgency == "find":
                        winsound.Beep(1000, 120)
                    else:
                        winsound.Beep(880, 140)
                except Exception:
                    pass
            else:
                print("\a", end="", flush=True)

        threading.Thread(target=_tone_worker, daemon=True).start()

    def is_on_cooldown(self, cooldown_key: str) -> bool:
        """Checks whether an event key is currently under cooldown."""
        now = time.monotonic()
        with self.cooldown_lock:
            last_time = self.last_spoken.get(cooldown_key)
            if last_time is None:
                return False
            return (now - last_time) < self.cooldown_seconds

    def enqueue_announcement(
        self,
        text: str,
        cooldown_key: str,
        bypass_enabled: bool = False,
        tone: Optional[str] = None,
    ) -> bool:
        """Inserts an announcement into the size-1 queue, replacing any stale item."""
        if (not self.enabled and not bypass_enabled) or self.stop_event.is_set():
            return False

        if tone:
            self.play_alert_tone(tone)

        try:
            self.speech_queue.get_nowait()
        except Empty:
            pass

        try:
            self.speech_queue.put_nowait((text, cooldown_key, bypass_enabled))
            return True
        except Full:
            return False

    def repeat_last(self) -> bool:
        """Repeats the most recent spoken announcement on user demand."""
        return self.enqueue_announcement(
            self.last_spoken_text,
            f"repeat_{int(time.monotonic() * 10)}",
            bypass_enabled=True,
        )

    def _try_acquire_speech(self, cooldown_key: str) -> bool:
        """Atomically checks and claims the cooldown slot right before speaking."""
        now = time.monotonic()
        with self.cooldown_lock:
            last_time = self.last_spoken.get(cooldown_key)
            if last_time is not None and (now - last_time) < self.cooldown_seconds:
                return False
            self.last_spoken[cooldown_key] = now
            return True

    def _worker_loop(self) -> None:
        """Audio thread loop consuming queued announcements asynchronously."""
        while not self.stop_event.is_set():
            try:
                item: Optional[Tuple[str, str, bool]] = self.speech_queue.get(timeout=0.2)
            except Empty:
                continue

            if item is None or self.stop_event.is_set():
                break

            text, cooldown_key, bypass_enabled = item
            if not self.enabled and not bypass_enabled:
                continue

            if self._try_acquire_speech(cooldown_key):
                self.last_spoken_text = text
                self._speak(text)

    def _speak(self, text: str) -> None:
        """Speaks text offline using Windows Speech on PC or espeak-ng on Raspberry Pi."""
        print(f"[Voice Guidance] {text}")
        if os.name == "nt":
            safe_text = text.replace("'", "''")
            ps_script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Volume = 100; "
                "$s.Rate = 1; "
                f"$s.Speak('{safe_text}')"
            )
            encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
            subprocess.run(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return

        try:
            subprocess.run(
                ["espeak-ng", "-v", self.voice, "-s", str(self.rate), text],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            pass