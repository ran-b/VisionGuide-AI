"""Horizontal zone, distance tier, safe-corridor recommendation, lighting, and wall/stairs detection."""

from typing import List, Tuple, TYPE_CHECKING
import cv2
import numpy as np

if TYPE_CHECKING:
    from detection.object_detector import Detection


class PositionEstimator:
    """Provides spatial awareness, safe walking direction, ambient lighting, and floor/wall/stairs cues."""

    def __init__(self, left_boundary: float = 1.0 / 3.0, right_boundary: float = 2.0 / 3.0) -> None:
        if not (0.0 < left_boundary < right_boundary < 1.0):
            raise ValueError("Boundaries must satisfy 0 < left_boundary < right_boundary < 1.")
        self.left_boundary: float = left_boundary
        self.right_boundary: float = right_boundary
        self._stairs_streak: int = 0
        self._wall_streak: int = 0

    def estimate_position(self, bbox: Tuple[int, int, int, int], frame_width: int) -> str:
        """Computes the horizontal zone ('left', 'center', or 'right')."""
        if frame_width <= 0:
            raise ValueError("Frame width must be strictly positive.")

        x_min, _, x_max, _ = bbox
        x_center = (x_min + x_max) / 2.0

        if x_center < frame_width * self.left_boundary:
            return "left"
        if x_center <= frame_width * self.right_boundary:
            return "center"
        return "right"

    def estimate_distance(
        self,
        bbox: Tuple[int, int, int, int],
        frame_width: int,
        frame_height: int,
    ) -> str:
        """Estimates calibrated proximity ('very close', 'near', or 'far') for embedded camera FOV."""
        if frame_width <= 0 or frame_height <= 0:
            raise ValueError("Frame dimensions must be strictly positive.")

        x1, y1, x2, y2 = bbox
        box_w = max(0, x2 - x1)
        box_h = max(0, y2 - y1)
        area_ratio = (box_w * box_h) / float(frame_width * frame_height)
        height_ratio = box_h / float(frame_height)

        if area_ratio >= 0.36 or height_ratio >= 0.80:
            return "very close"
        if area_ratio >= 0.10 or height_ratio >= 0.42:
            return "near"
        return "far"

    def assess_lighting(self, frame: np.ndarray) -> str:
        """Classifies ambient room brightness as 'dark', 'dim', or 'bright'."""
        if frame is None or frame.size == 0:
            return "dark"
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean_val = float(np.mean(gray))
        if mean_val < 30.0:
            return "dark"
        if mean_val < 70.0:
            return "dim"
        return "bright"

    def recommend_safe_path(
        self,
        detections: List["Detection"],
        stairs_ahead: bool = False,
        wall_close: bool = False,
    ) -> str:
        """Determines the clearest walking corridor ('center', 'left', 'right', or 'blocked')."""
        if wall_close:
            return "blocked"

        zone_risk = {"left": 0.0, "center": 0.0, "right": 0.0}
        if stairs_ahead:
            zone_risk["center"] += 5.0

        for det in detections:
            zone = det.position or "center"
            if zone not in zone_risk:
                continue
            if det.distance == "very close" or det.is_approaching:
                zone_risk[zone] += 4.0
            elif det.distance == "near":
                zone_risk[zone] += 2.0
            else:
                zone_risk[zone] += 0.5

        if zone_risk["center"] < 1.5:
            return "center"

        best_side = "left" if zone_risk["left"] <= zone_risk["right"] else "right"
        if zone_risk[best_side] >= 3.5:
            return "blocked"
        return best_side

    def is_stairs_ahead(
        self,
        frame: np.ndarray,
        min_steps: int = 5,
        min_brightness: float = 35.0,
    ) -> bool:
        """Detects staircase treads/risers with multi-frame confirmation to prevent floor/tile false positives."""
        if frame is None or frame.size == 0:
            self._stairs_streak = 0
            return False

        height, width = frame.shape[:2]
        roi = frame[int(height * 0.48) : int(height * 0.92), width // 5 : 4 * width // 5]
        if roi.size == 0:
            self._stairs_streak = 0
            return False

        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        if float(np.mean(gray)) < min_brightness:
            self._stairs_streak = 0
            return False

        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        sobel_y = np.abs(cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=3))
        sobel_x = np.abs(cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=3))

        mean_y = float(np.mean(sobel_y))
        mean_x = float(np.mean(sobel_x))

        # Require strong horizontal edge dominance over vertical edges
        if mean_y < 18.0 or mean_y < mean_x * 2.1:
            self._stairs_streak = 0
            return False

        # Ensure edges span across the width of the walking path (not a small narrow object)
        strong_edge_rows = np.mean(sobel_y > 45.0, axis=1)
        row_profile = np.mean(sobel_y, axis=1) * (strong_edge_rows > 0.35)

        kernel = np.ones(5, dtype=np.float32) / 5.0
        smooth_profile = np.convolve(row_profile, kernel, mode="same")

        peak_thresh = max(24.0, float(np.mean(smooth_profile) + 1.0 * np.std(smooth_profile)))
        min_step_spacing = max(6, roi.shape[0] // 20)

        peaks = []
        for y in range(1, len(smooth_profile) - 1):
            val = smooth_profile[y]
            if val >= peak_thresh and val >= smooth_profile[y - 1] and val >= smooth_profile[y + 1]:
                if not peaks or (y - peaks[-1]) >= min_step_spacing:
                    peaks.append(y)

        if len(peaks) < min_steps:
            self._stairs_streak = 0
            return False

        spacings = np.diff(peaks)
        # Require regular step spacing (reject irregular tile patterns or clutter)
        if float(np.std(spacings)) / max(1.0, float(np.mean(spacings))) > 0.35:
            self._stairs_streak = 0
            return False

        self._stairs_streak = min(5, self._stairs_streak + 1)
        return self._stairs_streak >= 3

    def is_wall_close(
        self,
        frame: np.ndarray,
        edge_threshold: float = 0.008,
        min_brightness: float = 35.0,
    ) -> bool:
        """Detects a close, uniform blocking surface while ignoring open hallways and smooth floors."""
        if frame is None or frame.size == 0:
            self._wall_streak = 0
            return False

        height, width = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        if float(np.mean(gray)) < min_brightness:
            self._wall_streak = 0
            return False

        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        # Lower Canny thresholds so subtle floor lines / baseboards ARE detected and won't look like a blank wall
        edges = cv2.Canny(blurred, 30, 100)

        center_roi = gray[height // 5 : 4 * height // 5, width // 5 : 4 * width // 5]
        upper_edges = edges[height // 6 : height // 2, width // 4 : 3 * width // 4]
        lower_edges = edges[height // 2 : 5 * height // 6, width // 4 : 3 * width // 4]

        upper_edge_ratio = float(np.count_nonzero(upper_edges)) / float(upper_edges.size)
        lower_edge_ratio = float(np.count_nonzero(lower_edges)) / float(lower_edges.size)
        luminance_std = float(np.std(center_roi))

        # A truly close wall fills both upper and lower center with almost zero edges AND low luminance spread
        is_flat_surface = (
            upper_edge_ratio < edge_threshold
            and lower_edge_ratio < edge_threshold
            and luminance_std < 18.0
        )

        if is_flat_surface:
            self._wall_streak = min(6, self._wall_streak + 1)
        else:
            self._wall_streak = 0

        return self._wall_streak >= 4
