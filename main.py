import time
import tkinter as tk
#importit mn files
from audio.voice_manager import VoiceManager
from camera.camera_manager import CameraManager
from detection.object_detector import ObjectDetector
from hardware_controls import HardwareControls
from imu_monitor import MPUMonitor
from interface.app_interface import AppInterface
from position.position_estimator import PositionEstimator


def main() -> None:
    root = tk.Tk()
    camera_manager = CameraManager(camera_index=0, width=320, height=240)
    detector = ObjectDetector(model_path="yolov8n_ncnn_model", confidence_threshold=0.50, image_size=256)
    position_estimator = PositionEstimator()
    voice_manager = VoiceManager(cooldown_seconds=4.0, enabled=True, voice="en", rate=155)
    app = AppInterface(root=root, camera_manager=camera_manager, detector=detector, position_estimator=position_estimator, voice_manager=voice_manager)

    def start_ai() -> None:
        voice_manager.enqueue_announcement("Navigation started.", f"nav_start_{int(time.monotonic())}")
        root.after(0, app.start_detection)

    def pause_ai() -> None:
        voice_manager.enqueue_announcement("Navigation paused.", f"nav_pause_{int(time.monotonic())}")
        if hasattr(app, "stop_detection"):
            root.after(0, app.stop_detection)

    def describe_ai() -> None:
        root.after(0, app.describe_scene)

    def shutdown_ai() -> None:
        voice_manager.enqueue_announcement("Shutting down system.", f"nav_off_{int(time.monotonic())}")

    hw=HardwareControls(on_start_callback=start_ai, on_pause_callback=pause_ai, on_describe_callback=describe_ai, on_shutdown_callback=shutdown_ai)
    app.hardware_controls=hw

    def on_fall_detected() -> None:
        hw.alert_error()
        voice_manager.enqueue_announcement(
            "Fall detected. Please confirm you are safe.",
            f"fall_alert_{int(time.monotonic())}",
            bypass_enabled=True,
            tone="danger",
        )

    def on_stair_scan(active: bool) -> None:
        if active:
            hw.alert_hazard()
            voice_manager.enqueue_announcement(
                "Ground scan active. Watch for stairs or step edges.",
                "stair_scan_on",
                tone="caution",
            )

    imu = MPUMonitor(on_fall_callback=on_fall_detected, on_stair_scan_callback=on_stair_scan)
    imu.start()

    hw.set_ready(True)
    voice_manager.enqueue_announcement("VisionGuide ready. Press start button to begin.", "boot_ready")
    try:
        root.mainloop()
    finally:
        imu.stop()
        hw.cleanup()


if __name__ == "__main__":
    main()
