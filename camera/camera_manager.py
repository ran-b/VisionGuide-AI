from typing import Optional, Tuple
import cv2
import numpy as np

try:
    from picamera2 import Picamera2
    HAS_PICAMERA2 = True
except ImportError:
    Picamera2 = None
    HAS_PICAMERA2 = False


class CameraManager:
    """Manages camera initialization, frame capture, and cleanup."""

    def __init__(self, camera_index: int = 0, width: int = 640, height: int = 480) -> None:
        self.camera_index: int = camera_index
        self.width: int = width
        self.height: int = height
        self.is_opened: bool = False
        self.cap: Optional[cv2.VideoCapture] = None
        self.picam2: Optional[object] = None

    def open(self) -> bool:
        """Opens the Raspberry Pi Camera via Picamera2, falling back to OpenCV."""
        self.release()

        if HAS_PICAMERA2:
            try:
                picam2 = Picamera2(self.camera_index)
                config = picam2.create_preview_configuration(
                    main={"size": (self.width, self.height), "format": "RGB888"}
                )
                picam2.configure(config)
                picam2.start()
                self.picam2 = picam2
                self.is_opened = True
                return True
            except Exception as exc:
                print(f"[CameraManager] Picamera2 open failed: {exc}")
                self.picam2 = None

        cap = cv2.VideoCapture(self.camera_index)
        if cap is None or not cap.isOpened():
            if cap is not None:
                cap.release()
            self.cap = None
            self.is_opened = False
            return False

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.cap = cap
        self.is_opened = True
        return True

    def read_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        """Captures a BGR frame from Picamera2 or OpenCV."""
        if not self.is_opened:
            return False, None

        if self.picam2 is not None:
            try:
                rgb_frame = self.picam2.capture_array()
                if rgb_frame is None:
                    return False, None
                bgr_frame = cv2.cvtColor(rgb_frame, cv2.COLOR_RGB2BGR)
                return True, bgr_frame
            except Exception as exc:
                print(f"[CameraManager] Picamera2 capture failed: {exc}")
                self.is_opened = False
                return False, None

        if self.cap is None:
            return False, None

        ret, frame = self.cap.read()
        if not ret or frame is None:
            self.is_opened = False
            return False, None

        return True, frame

    def release(self) -> None:
        """Cleanly releases the camera resource."""
        if self.picam2 is not None:
            try:
                self.picam2.stop()
                self.picam2.close()
            except Exception:
                pass
            finally:
                self.picam2 = None

        if self.cap is not None:
            try:
                self.cap.release()
            finally:
                self.cap = None

        self.is_opened = False
