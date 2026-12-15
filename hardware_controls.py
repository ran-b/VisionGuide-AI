import subprocess
import time
from gpiozero import Button, Buzzer


class HardwareControls:
    def __init__(self, on_start_callback=None, on_pause_callback=None, on_describe_callback=None, on_shutdown_callback=None) -> None:
        self.on_start_callback = on_start_callback
        self.on_pause_callback = on_pause_callback
        self.on_describe_callback = on_describe_callback
        self.on_shutdown_callback = on_shutdown_callback
        self.is_running = False
        self._last_beep = 0.0
        self._shutdown_triggered = False
        self.buzzer = Buzzer(25)
        self.shutdown_btn = Button(23, hold_time=2.0, bounce_time=0.05)
        self.shutdown_btn.when_held = self._trigger_safe_shutdown
        self.shutdown_btn.when_released = self._handle_btn1_release
        self.start_btn = Button(24, bounce_time=0.15)
        self.start_btn.when_pressed = self._toggle_start_pause

    def set_ready(self, ready: bool = True) -> None:
        if ready:
            self.buzzer.beep(on_time=0.1, off_time=0.1, n=2, background=True)

    def alert_hazard(self) -> None:
        now = time.monotonic()
        if now - self._last_beep >= 2.2:
            self._last_beep = now
            self.buzzer.beep(on_time=0.08, off_time=0.08, n=2, background=True)

    def alert_error(self) -> None:
        self.buzzer.beep(on_time=0.25, off_time=0.12, n=3, background=True)

    def _handle_btn1_release(self) -> None:
        if self._shutdown_triggered:
            return
        self.buzzer.beep(on_time=0.06, off_time=0.04, n=1, background=True)
        if self.on_describe_callback is not None:
            self.on_describe_callback()

    def _toggle_start_pause(self) -> None:
        self.is_running = not self.is_running
        if self.is_running:
            self.buzzer.beep(on_time=0.18, off_time=0.05, n=1, background=True)
            if self.on_start_callback is not None:
                self.on_start_callback()
        else:
            self.buzzer.beep(on_time=0.06, off_time=0.06, n=2, background=True)
            if self.on_pause_callback is not None:
                self.on_pause_callback()

    def _trigger_safe_shutdown(self) -> None:
        self._shutdown_triggered = True
        if self.on_shutdown_callback is not None:
            self.on_shutdown_callback()
        self.buzzer.beep(on_time=0.4, off_time=0.1, n=1, background=False)
        subprocess.Popen(["sudo", "shutdown", "-h", "now"])

    def cleanup(self) -> None:
        self.buzzer.off()
