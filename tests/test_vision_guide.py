"""Unit and integration test suite for VisionGuide AI."""

import time
from unittest.mock import MagicMock, patch
import cv2
import numpy as np
import pytest

from audio.voice_manager import VoiceManager
from camera.camera_manager import CameraManager
from detection.object_detector import ObjectDetector
from position.position_estimator import PositionEstimator


def test_position_estimator_spatial_and_navigation():
    """Verifies zones, distance tiers, lighting, safe corridor routing, wall, and stairs detection."""
    estimator = PositionEstimator()
    assert estimator.estimate_position((10, 50, 90, 200), 600) == "left"
    assert estimator.estimate_position((250, 50, 350, 200), 600) == "center"
    assert estimator.estimate_position((450, 50, 580, 200), 600) == "right"

    assert estimator.estimate_distance((0, 0, 500, 400), 640, 480) == "very close"
    assert estimator.estimate_distance((0, 0, 200, 150), 640, 480) == "near"
    assert estimator.estimate_distance((0, 0, 60, 50), 640, 480) == "far"

    assert estimator.assess_lighting(np.full((100, 100, 3), 15, dtype=np.uint8)) == "dark"
    assert estimator.assess_lighting(np.full((100, 100, 3), 50, dtype=np.uint8)) == "dim"
    assert estimator.assess_lighting(np.full((100, 100, 3), 150, dtype=np.uint8)) == "bright"

    assert estimator.recommend_safe_path([], stairs_ahead=False, wall_close=False) == "center"
    assert estimator.recommend_safe_path([], stairs_ahead=True, wall_close=False) == "left"
    assert estimator.recommend_safe_path([], stairs_ahead=False, wall_close=True) == "blocked"

    wall_frame = np.full((480, 640, 3), 180, dtype=np.uint8)
    assert estimator.is_wall_close(wall_frame) is True
    assert estimator.is_stairs_ahead(wall_frame) is False

    tiled_floor = np.full((480, 640, 3), 185, dtype=np.uint8)
    for y in range(0, 480, 45):
        cv2.line(tiled_floor, (0, y), (640, y), (90, 90, 90), 2)
    for x in range(0, 640, 45):
        cv2.line(tiled_floor, (x, 0), (x, 480), (90, 90, 90), 2)
    assert estimator.is_stairs_ahead(tiled_floor) is False

    stairs_frame = np.full((480, 640, 3), 170, dtype=np.uint8)
    for sy in [230, 255, 285, 320, 360, 405]:
        cv2.rectangle(stairs_frame, (80, sy), (560, sy + 8), (85, 85, 85), -1)
        cv2.line(stairs_frame, (80, sy), (560, sy), (40, 40, 40), 2)
    assert estimator.is_stairs_ahead(stairs_frame) is True

    with pytest.raises(ValueError):
        estimator.estimate_position((10, 10, 20, 20), 0)


def test_object_detector_tracking_risk_and_low_light():
    """Verifies threshold clamping, CLAHE low-light boost, IoU approach tracking, and risk sorting."""
    detector = ObjectDetector(confidence_threshold=0.50)

    detector.set_confidence_threshold(0.05)
    assert detector.get_confidence_threshold() == 0.20
    detector.set_confidence_threshold(0.99)
    assert detector.get_confidence_threshold() == 0.90
    detector.set_confidence_threshold(0.60)
    assert detector.get_confidence_threshold() == 0.60

    dark_frame = np.full((240, 320, 3), 35, dtype=np.uint8)
    enhanced, boosted = detector.enhance_low_light(dark_frame)
    assert boosted is True and enhanced.shape == dark_frame.shape

    box_p1 = MagicMock()
    box_p1.conf = [0.90]
    box_p1.cls = [0]
    box_p1.xyxy = [np.array([220, 100, 340, 300])]

    mock_res1 = MagicMock()
    mock_res1.boxes = [box_p1]
    mock_res1.names = {0: "person", 56: "chair"}

    detector.model = MagicMock()
    detector.model.predict.return_value = [mock_res1]

    estimator = PositionEstimator()
    frame = np.zeros((480, 600, 3), dtype=np.uint8)
    dets1 = detector.detect(frame, estimator)
    assert len(dets1) == 1
    assert dets1[0].track_id == 1
    assert dets1[0].is_approaching is False

    box_p2 = MagicMock()
    box_p2.conf = [0.88]
    box_p2.cls = [0]
    box_p2.xyxy = [np.array([200, 80, 380, 360])]

    box_chair = MagicMock()
    box_chair.conf = [0.95]
    box_chair.cls = [56]
    box_chair.xyxy = [np.array([10, 10, 60, 60])]

    mock_res2 = MagicMock()
    mock_res2.boxes = [box_chair, box_p2]
    mock_res2.names = {0: "person", 56: "chair"}
    detector.model.predict.return_value = [mock_res2]

    dets2 = detector.detect(frame, estimator)
    assert len(dets2) == 2
    assert dets2[0].class_name_en == "person"
    assert dets2[0].track_id == 1
    assert dets2[0].is_approaching is True
    assert dets2[1].class_name_en == "chair"


def test_voice_manager_queue_replacement_and_repeat():
    """Verifies that Queue(maxsize=1) replaces stale items and repeat_last re-queues the last phrase."""
    vm = VoiceManager(cooldown_seconds=4.0, enabled=True)
    assert vm.enqueue_announcement("Chair near on the right.", "chair_right_near") is True
    assert vm.enqueue_announcement("Person very close on the left.", "person_left_very close") is True

    assert vm.speech_queue.qsize() == 1
    queued_text, queued_key, _ = vm.speech_queue.get_nowait()
    assert queued_text == "Person very close on the left."
    assert queued_key == "person_left_very close"

    vm.last_spoken_text = "Caution, stairs detected ahead."
    assert vm.repeat_last() is True
    rep_text, _, bypass = vm.speech_queue.get_nowait()
    assert rep_text == "Caution, stairs detected ahead."
    assert bypass is True


def test_voice_manager_atomic_cooldown():
    """Verifies suppression during cooldown and reactivation after expiration."""
    vm = VoiceManager(cooldown_seconds=0.3, enabled=True)
    assert vm.is_on_cooldown("person_left_near") is False
    assert vm._try_acquire_speech("person_left_near") is True
    assert vm.is_on_cooldown("person_left_near") is True
    assert vm._try_acquire_speech("person_left_near") is False
    assert vm._try_acquire_speech("person_right_near") is True

    time.sleep(0.35)
    assert vm.is_on_cooldown("person_left_near") is False


def test_camera_manager_startup_failure_and_disconnect():
    """Verifies both camera failure scenarios: startup failure and mid-stream disconnection."""
    with patch("cv2.VideoCapture") as mock_cap_cls:
        broken_cap = MagicMock()
        broken_cap.isOpened.return_value = False
        mock_cap_cls.return_value = broken_cap

        cam = CameraManager()
        assert cam.open() is False
        assert cam.is_opened is False
        broken_cap.release.assert_called_once()

    with patch("cv2.VideoCapture") as mock_cap_cls:
        live_cap = MagicMock()
        live_cap.isOpened.return_value = True
        dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        live_cap.read.side_effect = [(True, dummy_frame), (False, None)]
        mock_cap_cls.return_value = live_cap

        cam = CameraManager()
        assert cam.open() is True
        ret1, frame1 = cam.read_frame()
        assert ret1 is True and frame1 is not None

        ret2, frame2 = cam.read_frame()
        assert ret2 is False and frame2 is None
        assert cam.is_opened is False

        cam.release()
        live_cap.release.assert_called_once()