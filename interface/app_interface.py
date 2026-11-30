"""Tkinter GUI and multi-thread orchestration module."""

import threading
import time
import tkinter as tk
from typing import List, Optional
import cv2
import numpy as np
from PIL import Image, ImageTk

from audio.voice_manager import VoiceManager
from camera.camera_manager import CameraManager
from detection.object_detector import Detection, ObjectDetector
from position.position_estimator import PositionEstimator


class AppInterface:
    """Lightweight local interface controlling object detection, scene narration, and telemetry."""

    def __init__(
        self,
        root: tk.Tk,
        camera_manager: CameraManager,
        detector: ObjectDetector,
        position_estimator: PositionEstimator,
        voice_manager: VoiceManager,
    ) -> None:
        self.root: tk.Tk = root
        self.camera_manager: CameraManager = camera_manager
        self.detector: ObjectDetector = detector
        self.position_estimator: PositionEstimator = position_estimator
        self.voice_manager: VoiceManager = voice_manager

        self.vision_stop_event: threading.Event = threading.Event()
        self.vision_thread: Optional[threading.Thread] = None
        self.state_lock: threading.Lock = threading.Lock()

        self.latest_frame: Optional[np.ndarray] = None
        self.latest_detections: List[Detection] = []
        self.latest_stairs_ahead: bool = False
        self.status_message: str = "Ready. Click 'Start' to begin detection."
        self.confidence_var: tk.DoubleVar = tk.DoubleVar(
            value=self.detector.get_confidence_threshold() * 100.0
        )
        self._photo_image: Optional[ImageTk.PhotoImage] = None

        self._build_ui()
        self.voice_manager.start()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._refresh_ui_loop()

    def _build_ui(self) -> None:
        """Builds high-contrast graphical controls."""
        self.root.title("VisionGuide AI -- Embedded Visual Assistance")
        self.root.configure(bg="#1E293B")
        self.root.resizable(False, False)

        header = tk.Label(
            self.root,
            text="VisionGuide AI -- Smart Spatial Visual Assistance",
            font=("Arial", 14, "bold"),
            fg="#F8FAFC",
            bg="#0F172A",
            pady=10,
        )
        header.pack(fill=tk.X)

        self.canvas = tk.Canvas(
            self.root,
            width=self.camera_manager.width,
            height=self.camera_manager.height,
            bg="#0F172A",
            highlightthickness=2,
            highlightbackground="#38BDF8",
        )
        self.canvas.pack(padx=12, pady=10)

        controls_frame = tk.Frame(self.root, bg="#1E293B")
        controls_frame.pack(fill=tk.X, padx=12, pady=4)

        self.btn_start = tk.Button(
            controls_frame,
            text="Start",
            command=self.start_detection,
            font=("Arial", 10, "bold"),
            bg="#16A34A",
            fg="white",
            width=10,
            pady=6,
        )
        self.btn_start.pack(side=tk.LEFT, padx=4)

        self.btn_stop = tk.Button(
            controls_frame,
            text="Stop",
            command=self.stop_detection,
            font=("Arial", 10, "bold"),
            bg="#DC2626",
            fg="white",
            width=10,
            pady=6,
        )
        self.btn_stop.pack(side=tk.LEFT, padx=4)

        self.btn_voice = tk.Button(
            controls_frame,
            text="Voice: On",
            command=self.toggle_voice,
            font=("Arial", 10, "bold"),
            bg="#0284C7",
            fg="white",
            width=12,
            pady=6,
        )
        self.btn_voice.pack(side=tk.LEFT, padx=4)

        self.btn_describe = tk.Button(
            controls_frame,
            text="Describe Scene",
            command=self.describe_scene,
            font=("Arial", 10, "bold"),
            bg="#7C3AED",
            fg="white",
            width=15,
            pady=6,
        )
        self.btn_describe.pack(side=tk.LEFT, padx=4)

        slider_frame = tk.Frame(self.root, bg="#1E293B")
        slider_frame.pack(fill=tk.X, padx=12, pady=6)

        tk.Label(
            slider_frame,
            text="Confidence Threshold (%):",
            font=("Arial", 10, "bold"),
            fg="#F8FAFC",
            bg="#1E293B",
        ).pack(side=tk.LEFT, padx=5)

        self.threshold_scale = tk.Scale(
            slider_frame,
            from_=20,
            to=90,
            orient=tk.HORIZONTAL,
            variable=self.confidence_var,
            command=self.on_threshold_change,
            bg="#1E293B",
            fg="#F8FAFC",
            highlightthickness=0,
            length=260,
        )
        self.threshold_scale.pack(side=tk.LEFT, padx=8)

        self.status_label = tk.Label(
            self.root,
            text=self.status_message,
            font=("Arial", 10),
            fg="#E2E8F0",
            bg="#0F172A",
            anchor="w",
            padx=10,
            pady=8,
        )
        self.status_label.pack(fill=tk.X, pady=(6, 0))

    def start_detection(self) -> None:
        """Starts the video capture and AI inference thread."""
        if self.vision_thread is not None and self.vision_thread.is_alive():
            return

        self.vision_stop_event.clear()
        with self.state_lock:
            self.status_message = "Initializing camera and AI model..."

        self.vision_thread = threading.Thread(
            target=self._vision_loop,
            name="VisionLoopThread",
            daemon=True,
        )
        self.vision_thread.start()

    def stop_detection(self) -> None:
        """Signals the vision loop to stop without killing the audio thread."""
        self.vision_stop_event.set()
        with self.state_lock:
            self.status_message = "Detection stopped by user."

    def toggle_voice(self) -> None:
        """Toggles voice synthesis on or off."""
        new_state = not self.voice_manager.enabled
        self.voice_manager.set_enabled(new_state)
        self.btn_voice.config(
            text="Voice: On" if new_state else "Voice: Off",
            bg="#0284C7" if new_state else "#64748B",
        )

    def describe_scene(self) -> None:
        """Speaks an on-demand summary of stairs and all currently detected objects."""
        with self.state_lock:
            detections = list(self.latest_detections)
            stairs_ahead = self.latest_stairs_ahead

        parts = []
        if stairs_ahead:
            parts.append("stairs ahead")
        for det in detections[:4]:
            zone = det.position or "center"
            location = "in the center" if zone == "center" else f"on the {zone}"
            parts.append(f"{det.label} {det.distance} {location}")

        safe_dir = self.position_estimator.recommend_safe_path(detections, stairs_ahead=stairs_ahead, wall_close=False)
        hint = {"center": "Path ahead is clear.", "left": "Suggest moving slightly left.", "right": "Suggest moving slightly right.", "blocked": "Path blocked, stop and check surroundings."}.get(safe_dir, "")
        summary = f"Scene overview: {hint}" if not parts else "Scene overview: " + ", ".join(parts) + f". {hint}"

        self.voice_manager.enqueue_announcement(summary, f"scene_{int(time.monotonic())}")

    def on_threshold_change(self, value: str) -> None:
        """Updates the confidence threshold in a thread-safe manner."""
        self.detector.set_confidence_threshold(float(value) / 100.0)

    @staticmethod
    def _format_announcement(detection: Detection) -> str:
        """Formats a priority-aware spoken announcement with proximity and motion context."""
        zone = detection.position or "center"
        location = "in the center" if zone == "center" else f"on the {zone}"

        if detection.is_approaching:
            return f"Warning, {detection.label} approaching fast {location}!"
        if detection.distance == "very close":
            return f"Caution, {detection.label} very close {location}."
        return f"{detection.label.capitalize()} {detection.distance} {location}."

    def _vision_loop(self) -> None:
        """Video acquisition and inference loop (Thread 1), sole owner of the camera."""
        try:
            if not self.camera_manager.open():
                with self.state_lock:
                    self.status_message = "Error: USB webcam not found or inaccessible."
                if getattr(self, "hardware_controls", None): self.hardware_controls.alert_error()
                self.voice_manager.enqueue_announcement("Alert: Camera not detected. Check USB cable.", "cam_open_err")
                return

            if not self.detector.load_model():
                with self.state_lock:
                    self.status_message = "Error: Failed to load YOLOv8n model."
                return

            with self.state_lock:
                self.status_message = "Detection running..."

            ai_lock = threading.Lock()
            ai_state = {
                "frame": None,
                "detections": [],
                "stairs": False,
                "wall": False,
                "low_light": False,
            }

            def _ai_worker() -> None:
                while not self.vision_stop_event.is_set():
                    with ai_lock:
                        work_frame = None if ai_state["frame"] is None else ai_state["frame"].copy()
                        ai_state["frame"] = None
                    if work_frame is None:
                        time.sleep(0.01)
                        continue
                    proc, low_light = self.detector.enhance_low_light(work_frame)
                    dets = self.detector.detect(proc, self.position_estimator)
                    stairs = self.position_estimator.is_stairs_ahead(proc)
                    wall = (
                        not dets
                        and not stairs
                        and self.position_estimator.is_wall_close(proc)
                    )
                    with ai_lock:
                        ai_state["detections"] = dets
                        ai_state["stairs"] = stairs
                        ai_state["wall"] = wall
                        ai_state["low_light"] = low_light

            ai_thread = threading.Thread(target=_ai_worker, name="AIWorkerThread", daemon=True)
            ai_thread.start()

            while not self.vision_stop_event.is_set():
                loop_start = time.monotonic()
                ret, frame = self.camera_manager.read_frame()
                if not ret or frame is None:
                    with self.state_lock:
                        self.status_message = "Error: USB webcam disconnected during capture."
                    if getattr(self, "hardware_controls", None): self.hardware_controls.alert_error()
                    self.voice_manager.enqueue_announcement("Warning: Camera disconnected. Navigation paused.", "cam_disc_err")
                    self.vision_stop_event.set()
                    break

                with ai_lock:
                    if ai_state["frame"] is None:
                        ai_state["frame"] = frame
                    detections = list(ai_state["detections"])
                    stairs_ahead = ai_state["stairs"]
                    wall_close = ai_state["wall"]
                    low_light_active = ai_state["low_light"]

                annotated = self.detector.draw_detections(
                    frame.copy(),
                    detections,
                    low_light_active=low_light_active,
                )

                if stairs_ahead:
                    cv2.rectangle(annotated, (10, 10), (annotated.shape[1] - 10, 52), (0, 140, 255), -1)
                    cv2.putText(
                        annotated,
                        "CAUTION: Stairs detected ahead!",
                        (20, 38),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (255, 255, 255),
                        2,
                        cv2.LINE_AA,
                    )
                elif wall_close:
                    cv2.rectangle(annotated, (10, 10), (annotated.shape[1] - 10, 52), (30, 30, 230), -1)
                    cv2.putText(
                        annotated,
                        "WARNING: Wall or close obstacle!",
                        (20, 38),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (255, 255, 255),
                        2,
                        cv2.LINE_AA,
                    )

                elapsed = max(1e-4, time.monotonic() - loop_start)
                fps = 1.0 / elapsed

                try:
                    lcd_rgb = cv2.cvtColor(cv2.resize(annotated, (240, 240)), cv2.COLOR_BGR2RGB)
                    with open("/dev/shm/lcd_frame.tmp", "wb") as lf:
                        lf.write(lcd_rgb.tobytes())
                    import os as _os
                    _os.replace("/dev/shm/lcd_frame.tmp", "/dev/shm/lcd_frame.rgb")
                except Exception:
                    pass

                with self.state_lock:
                    self.latest_frame = annotated
                    self.latest_detections = detections
                    self.latest_stairs_ahead = stairs_ahead
                    if stairs_ahead:
                        self.status_message = f"FPS: {fps:.1f} | CAUTION: Stairs detected ahead!"
                    elif wall_close:
                        self.status_message = f"FPS: {fps:.1f} | WARNING: Wall or flat surface very close ahead!"
                    else:
                        light_tag = " | Low-Light Boost: ON" if low_light_active else ""
                        self.status_message = f"FPS: {fps:.1f} | {len(detections)} object(s) tracked{light_tag}"

                if self.voice_manager.enabled:
                    if stairs_ahead and not self.voice_manager.is_on_cooldown("stairs_front"):
                        self.voice_manager.enqueue_announcement(
                            "Caution, stairs detected ahead.",
                            "stairs_front",
                        )
                    elif wall_close and not self.voice_manager.is_on_cooldown("wall_front"):
                        self.voice_manager.enqueue_announcement(
                            "Warning, wall or obstacle very close ahead.",
                            "wall_front",
                        )
                    elif detections:
                        prioritized = [d for d in detections if d.is_approaching] + [
                            d for d in detections if not d.is_approaching
                        ]
                        for det in prioritized:
                            zone = det.position or "center"
                            urgency = "approach" if det.is_approaching else det.distance
                            cooldown_key = f"{det.class_name_en}_{zone}_{urgency}"
                            if not self.voice_manager.is_on_cooldown(cooldown_key):
                                phrase = self._format_announcement(det)
                                self.voice_manager.enqueue_announcement(phrase, cooldown_key)
                                break
        finally:
            self.camera_manager.release()

    def _refresh_ui_loop(self) -> None:
        """Periodically refreshes the Tkinter canvas and status label in the main thread."""
        with self.state_lock:
            frame = None if self.latest_frame is None else self.latest_frame.copy()
            status = self.status_message

        self.status_label.config(text=status)

        if frame is not None:
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_image = Image.fromarray(rgb_frame)
            self._photo_image = ImageTk.PhotoImage(image=pil_image)
            self.canvas.create_image(0, 0, anchor=tk.NW, image=self._photo_image)

        self.root.after(30, self._refresh_ui_loop)

    def on_close(self) -> None:
        """Cleanly shuts down background threads and closes the window."""
        self.vision_stop_event.set()
        if self.vision_thread is not None and self.vision_thread.is_alive():
            self.vision_thread.join(timeout=1.5)
        self.voice_manager.stop()
        self.root.destroy()