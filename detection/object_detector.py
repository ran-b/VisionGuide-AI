"""Offline object detection, low-light enhancement, IoU tracking, and risk scoring module."""

from collections import deque
from dataclasses import dataclass
import threading
import time
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np

from position.position_estimator import PositionEstimator


@dataclass
class Detection:
    """Represents a validated object with spatial position, proximity, and motion tracking."""

    class_id: int
    class_name_en: str
    label: str
    confidence: float
    bbox: Tuple[int, int, int, int]
    position: Optional[str] = None
    distance: str = "near"
    track_id: Optional[int] = None
    is_approaching: bool = False
    risk_score: float = 0.0


class ObjectDetector:
    """Wraps YOLOv8n inference with CLAHE low-light boost, IoU tracking, and risk prioritization."""

    DEFAULT_TARGET_CLASSES: Dict[str, str] = {
        "person": "person",
        "chair": "chair",
        "couch": "couch",
        "bed": "bed",
        "dining table": "table",
        "tv": "television",
        "laptop": "laptop",
        "keyboard": "keyboard",
        "mouse": "mouse",
        "cell phone": "cell phone",
        "book": "book",
        "bottle": "bottle",
        "cup": "cup",
        "backpack": "backpack",
        "handbag": "handbag",
        "suitcase": "suitcase",
        "umbrella": "umbrella",
        "potted plant": "plant",
        "bench": "bench",
        "car": "car",
        "bicycle": "bicycle",
        "motorcycle": "motorcycle",
        "bus": "bus",
        "truck": "truck",
        "dog": "dog",
        "cat": "cat",
    }

    CLASS_DANGER_WEIGHTS: Dict[str, float] = {
        "car": 2.0,
        "bus": 2.0,
        "truck": 2.0,
        "motorcycle": 1.8,
        "bicycle": 1.6,
        "person": 1.4,
        "dog": 1.3,
        "chair": 1.2,
        "dining table": 1.2,
        "couch": 1.2,
        "bench": 1.2,
    }

    def __init__(
        self,
        model_path: str = "yolov8n.pt",
        confidence_threshold: float = 0.50,
        image_size: int = 320,
    ) -> None:
        self.model_path: str = model_path
        self.image_size: int = image_size
        self.target_classes: Dict[str, str] = dict(self.DEFAULT_TARGET_CLASSES)
        self._confidence_threshold: float = confidence_threshold
        self._threshold_lock: threading.Lock = threading.Lock()
        self.model = None

        self._clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        self._tracks: Dict[int, dict] = {}
        self._next_track_id: int = 1

    def load_model(self) -> bool:
        """Loads the local YOLOv8n model."""
        if self.model is not None:
            return True
        try:
            from ultralytics import YOLO

            self.model = YOLO(self.model_path)
            return True
        except Exception:
            self.model = None
            return False

    def get_confidence_threshold(self) -> float:
        """Returns the current confidence threshold in a thread-safe manner."""
        with self._threshold_lock:
            return self._confidence_threshold

    def set_confidence_threshold(self, threshold: float) -> None:
        """Dynamically updates the confidence threshold (clamped between 0.20 and 0.90)."""
        clamped = max(0.20, min(0.90, float(threshold)))
        with self._threshold_lock:
            self._confidence_threshold = clamped

    def enhance_low_light(self, frame: np.ndarray, brightness_threshold: float = 65.0) -> Tuple[np.ndarray, bool]:
        """Applies CLAHE contrast enhancement on the LAB luminance channel when scene is dim."""
        if frame is None or frame.size == 0:
            return frame, False

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean_brightness = float(np.mean(gray))
        if mean_brightness >= brightness_threshold or mean_brightness < 10.0:
            return frame, False

        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        l_chan, a_chan, b_chan = cv2.split(lab)
        l_enhanced = self._clahe.apply(l_chan)
        merged = cv2.merge((l_enhanced, a_chan, b_chan))
        return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR), True

    @staticmethod
    def _compute_iou(box_a: Tuple[int, int, int, int], box_b: Tuple[int, int, int, int]) -> float:
        """Computes Intersection-over-Union between two bounding boxes."""
        ax1, ay1, ax2, ay2 = box_a
        bx1, by1, bx2, by2 = box_b

        ix1 = max(ax1, bx1)
        iy1 = max(ay1, by1)
        ix2 = min(ax2, bx2)
        iy2 = min(ay2, by2)

        inter_w = max(0, ix2 - ix1)
        inter_h = max(0, iy2 - iy1)
        inter_area = inter_w * inter_h
        if inter_area == 0:
            return 0.0

        area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
        area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
        union_area = area_a + area_b - inter_area
        return inter_area / float(union_area) if union_area > 0 else 0.0

    def _update_tracking(self, detections: List[Detection]) -> None:
        """Assigns persistent track IDs and detects steady approach over a multi-frame time window."""
        now = time.monotonic()
        stale_ids = [tid for tid, t in self._tracks.items() if (now - t["last_seen"]) > 1.5]
        for tid in stale_ids:
            del self._tracks[tid]

        matched_track_ids = set()
        for det in detections:
            x1, y1, x2, y2 = det.bbox
            current_area = max(1, (x2 - x1) * (y2 - y1))

            best_tid = None
            best_iou = 0.25
            for tid, track in self._tracks.items():
                if tid in matched_track_ids or track["class_name"] != det.class_name_en:
                    continue
                iou = self._compute_iou(det.bbox, track["bbox"])
                if iou > best_iou:
                    best_iou = iou
                    best_tid = tid

            if best_tid is not None:
                matched_track_ids.add(best_tid)
                history = self._tracks[best_tid]["history"]
                history.append((now, current_area))

                ref_area = history[0][1]
                for old_t, old_area in history:
                    dt = now - old_t
                    if 0.25 <= dt <= 1.20:
                        ref_area = old_area
                        break

                growth_ratio = (current_area - ref_area) / float(ref_area)
                det.track_id = best_tid
                det.is_approaching = growth_ratio >= 0.16 and det.distance != "far"
                self._tracks[best_tid]["bbox"] = det.bbox
                self._tracks[best_tid]["last_seen"] = now
            else:
                new_id = self._next_track_id
                self._next_track_id += 1
                det.track_id = new_id
                det.is_approaching = False
                history = deque(maxlen=15)
                history.append((now, current_area))
                self._tracks[new_id] = {
                    "bbox": det.bbox,
                    "history": history,
                    "class_name": det.class_name_en,
                    "last_seen": now,
                }

    def _compute_risk_score(self, det: Detection) -> float:
        """Calculates an obstacle priority score combining danger class, proximity, zone, and approach."""
        danger_w = self.CLASS_DANGER_WEIGHTS.get(det.class_name_en, 1.0)
        dist_w = {"very close": 2.2, "near": 1.3, "far": 0.8}.get(det.distance, 1.0)
        zone_w = 1.4 if det.position == "center" else 1.0
        approach_w = 2.0 if det.is_approaching else 1.0
        return det.confidence * danger_w * dist_w * zone_w * approach_w

    def detect(
        self,
        frame: np.ndarray,
        position_estimator: Optional[PositionEstimator] = None,
    ) -> List[Detection]:
        """Detects target objects, tracks approach motion, and ranks by navigation risk."""
        if self.model is None or frame is None or frame.size == 0:
            return []

        threshold = self.get_confidence_threshold()
        frame_height, frame_width = frame.shape[:2]

        results = self.model.predict(
            source=frame,
            imgsz=self.image_size,
            conf=threshold,
            verbose=False,
        )

        detections: List[Detection] = []
        if not results:
            return detections

        result = results[0]
        boxes = getattr(result, "boxes", None)
        names = getattr(result, "names", {})
        if boxes is None:
            return detections

        for box in boxes:
            conf = float(box.conf[0])
            if conf < threshold:
                continue

            cls_id = int(box.cls[0])
            cls_name_en = str(names.get(cls_id, "")).lower()
            if cls_name_en not in self.target_classes:
                continue

            x1, y1, x2, y2 = [int(coord) for coord in box.xyxy[0].tolist()]
            x1 = max(0, min(x1, frame_width - 1))
            y1 = max(0, min(y1, frame_height - 1))
            x2 = max(0, min(x2, frame_width - 1))
            y2 = max(0, min(y2, frame_height - 1))
            bbox = (x1, y1, x2, y2)

            label = self.target_classes[cls_name_en]
            zone = None
            distance = "near"
            if position_estimator is not None:
                zone = position_estimator.estimate_position(bbox, frame_width)
                distance = position_estimator.estimate_distance(bbox, frame_width, frame_height)

            detections.append(
                Detection(
                    class_id=cls_id,
                    class_name_en=cls_name_en,
                    label=label,
                    confidence=conf,
                    bbox=bbox,
                    position=zone,
                    distance=distance,
                )
            )

        self._update_tracking(detections)
        for det in detections:
            det.risk_score = self._compute_risk_score(det)

        detections.sort(key=lambda d: d.risk_score, reverse=True)
        return detections

    def draw_detections(
        self,
        frame: np.ndarray,
        detections: List[Detection],
        low_light_active: bool = False,
        target_label: Optional[str] = None,
    ) -> np.ndarray:
        """Draws risk-colored bounding boxes, track IDs, distance tiers, and target highlights."""
        annotated = frame.copy()
        for det in detections:
            x1, y1, x2, y2 = det.bbox
            is_target = target_label is not None and det.label == target_label
            if is_target:
                color = (235, 190, 20)
            elif det.is_approaching or det.distance == "very close":
                color = (30, 30, 230)
            elif det.distance == "near":
                color = (0, 165, 255)
            else:
                color = (20, 160, 90)

            thickness = 3 if is_target else 2
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, thickness)

            id_txt = f"#{det.track_id} " if det.track_id is not None else ""
            zone_txt = f" | {det.position}" if det.position else ""
            approach_txt = " [APPROACHING!]" if det.is_approaching else ""
            target_txt = " [TARGET]" if is_target else ""
            text = f"{id_txt}{det.label.capitalize()} {int(det.confidence * 100)}% ({det.distance}{zone_txt}){approach_txt}{target_txt}"

            text_y = max(22, y1 - 8)
            cv2.putText(
                annotated,
                text,
                (x1, text_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.50,
                color,
                2,
                cv2.LINE_AA,
            )

        if low_light_active:
            cv2.putText(
                annotated,
                "LOW-LIGHT BOOST: ON",
                (10, annotated.shape[0] - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (56, 189, 248),
                2,
                cv2.LINE_AA,
            )
        return annotated