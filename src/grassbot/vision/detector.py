"""
Vision-based obstacle detection (Section 2.2.2 / 2.5.8 of the
report). Runs on the USB camera attached to the Pi.

IMPORTANT — read this before assuming "vision" means one model:
Custom-trained lawn models (like the bundled best.pt) are almost
always trained on a narrow, single-purpose dataset — in this case
just two classes, `grass` and `no grass` (a segmentation model with
no obstacle classes whatsoever). That model is excellent at its one
job — deciding whether the blade should spin — and useless at
recognising a person, pet, or object in the robot's path, because it
was never shown any.

So this module runs **two models in an ensemble** rather than
pretending one model can do both jobs:

  1. `grass_model`     -> best.pt (or your custom-trained grass/
                          no-grass model) -> blade engagement signal
  2. `obstacle_model`  -> a general-purpose detector (COCO-pretrained
                          yolov8, or your own custom obstacle model
                          once you train one — see training/README.md)
                          -> obstacle detections (broad or curated list, see config.yaml)

Detections are also passed through a short temporal-smoothing buffer
(`min_consecutive_frames`) before being trusted, which is one of the
single biggest real-world reliability upgrades available without
retraining anything: it filters out the one-frame flicker/false
positives every detector produces, at the cost of a few hundred
milliseconds of extra latency before a genuine obstacle triggers a
stop — an acceptable trade for a slow-moving lawn robot.
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

from grassbot.utils.logger import get_logger

log = get_logger("vision.detector")


@dataclass
class DetectionResult:
    frame_jpg: bytes | None = None
    detections: list = field(default_factory=list)
    grass_ratio: float = 0.0
    grass_detected: bool = False
    obstacle_class: str | None = None
    obstacle_conf: float = 0.0
    fps: int = 0
    timestamp: float = 0.0


class VisionDetector:
    def __init__(self, vision_cfg: dict):
        self.cfg = vision_cfg
        self._lock = threading.Lock()
        self._latest = DetectionResult()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        # Temporal smoothing buffers — an obstacle/grass reading only
        # "counts" once it has appeared in N consecutive frames.
        n = vision_cfg.get("min_consecutive_frames", 3)
        self._obstacle_history: deque = deque(maxlen=n)
        self._grass_history: deque = deque(maxlen=n)

        from ultralytics import YOLO

        # ---- Model 1: grass / no-grass (blade engagement) ----
        grass_path = vision_cfg["model_path"]
        if not os.path.exists(grass_path):
            log.warning(f"'{grass_path}' not found — grass detection disabled "
                        f"(blade will fall back to the HSV green-ratio check only).")
            self.grass_model = None
        else:
            log.info(f"Loading grass model: {grass_path}")
            # NCNN-exported folders don't reliably carry task metadata for
            # custom-trained models (Ultralytics falls back to guessing
            # "detect", which mismatches a segmentation head's class
            # indices and crashes .plot()) — force it explicitly.
            grass_task = "segment" if grass_path.endswith("_ncnn_model") or grass_path.endswith("_ncnn_model/") else None
            self.grass_model = YOLO(grass_path, task=grass_task) if grass_task else YOLO(grass_path)
            log.info(f"Grass model classes: {self.grass_model.names}")

        # ---- Model 2: general obstacle detection ----
        obstacle_path = vision_cfg.get("obstacle_model_path", vision_cfg["fallback_model_path"])
        if not os.path.exists(obstacle_path):
            obstacle_path = vision_cfg["fallback_model_path"]
        log.info(f"Loading obstacle model: {obstacle_path}")
        self.obstacle_model = YOLO(obstacle_path)
        log.info(f"Obstacle model classes: {list(self.obstacle_model.names.values())[:10]}...")

        if self.grass_model is None and self.obstacle_model is None:
            raise RuntimeError("No usable model found — check config.yaml -> vision paths.")

    # ------------------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)

    def latest(self) -> DetectionResult:
        with self._lock:
            return self._latest

    # ------------------------------------------------------------------
    def _open_camera(self) -> cv2.VideoCapture:
        cap = cv2.VideoCapture(self.cfg["camera_index"])
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg["frame_width"])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg["frame_height"])
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def _run_loop(self):
        cap = self._open_camera()
        if not cap.isOpened():
            log.error(f"Could not open camera index {self.cfg['camera_index']}")

        fps_t, fps_c, fps = time.time(), 0, 0
        obstacle_mode = self.cfg.get("obstacle_detection_mode", "broad")
        exclude = set(self.cfg.get("obstacle_exclude_classes", []))
        allow = set(self.cfg.get("obstacle_allow_classes", []))
        conf_thresh = self.cfg["confidence_threshold"]
        grass_min = self.cfg["grass_green_ratio_min"]
        infer_size = self.cfg.get("inference_size", 640)
        obstacle_every_n = max(1, self.cfg.get("obstacle_infer_every_n_frames", 1))
        frame_counter = 0
        last_obstacle_boxes = []  # reused on skipped frames so detections don't flicker to "none"

        while not self._stop_event.is_set():
            ok, frame = cap.read()
            if not ok or frame is None:
                blank = np.zeros((self.cfg["frame_height"], self.cfg["frame_width"], 3), np.uint8)
                cv2.putText(blank, "NO CAMERA SIGNAL", (60, blank.shape[0] // 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 1, (60, 60, 80), 2)
                self._publish(blank, [], 0.0, False, None, 0.0, fps)
                time.sleep(0.2)
                cap.release()
                cap = self._open_camera()
                continue

            fps_c += 1
            if time.time() - fps_t >= 1.0:
                fps, fps_c, fps_t = fps_c, 0, time.time()

            annotated = frame.copy()
            detections: list = []
            frame_counter += 1

            # ---- Pass 1: grass / no-grass (runs every frame — lighter model) ----
            grass_ratio = self._green_ratio(frame)
            grass_from_model = False
            if self.grass_model is not None:
                g_results = self.grass_model.predict(frame, conf=conf_thresh, imgsz=infer_size, verbose=False)
                annotated = g_results[0].plot(img=annotated, line_width=2)
                if g_results[0].boxes is not None:
                    for box in g_results[0].boxes:
                        cls_name = self.grass_model.names[int(box.cls[0])].lower().replace(" ", "_")
                        conf_val = float(box.conf[0])
                        detections.append({"class": cls_name, "conf": round(conf_val, 2), "source": "grass_model"})
                        if "no" not in cls_name and "grass" in cls_name:
                            grass_from_model = True

            # ---- Pass 2: obstacle detection (heavier model — only every Nth frame) ----
            obstacle_cls, obstacle_conf = None, 0.0
            if frame_counter % obstacle_every_n == 0:
                o_results = self.obstacle_model.predict(frame, conf=conf_thresh, imgsz=infer_size, verbose=False)
                annotated = o_results[0].plot(img=annotated, line_width=2)
                frame_boxes = []
                if o_results[0].boxes is not None:
                    for box in o_results[0].boxes:
                        cls_name = self.obstacle_model.names[int(box.cls[0])].lower().replace(" ", "_")
                        conf_val = float(box.conf[0])
                        x1, y1, x2, y2 = [int(v) for v in box.xyxy[0]]
                        frame_boxes.append({"class": cls_name, "conf": round(conf_val, 2), "box": [x1, y1, x2, y2], "source": "obstacle_model"})
                        if self._is_obstacle(cls_name, obstacle_mode, allow, exclude) and conf_val > obstacle_conf:
                            obstacle_cls, obstacle_conf = cls_name, conf_val
                last_obstacle_boxes = frame_boxes
            else:
                # Skipped frame: reuse the last real obstacle-model result so the
                # smoothing buffer and UI don't flicker to "nothing detected"
                # every frame in between actual inferences.
                for b in last_obstacle_boxes:
                    if self._is_obstacle(b["class"], obstacle_mode, allow, exclude) and b["conf"] > obstacle_conf:
                        obstacle_cls, obstacle_conf = b["class"], b["conf"]
            detections.extend(last_obstacle_boxes)

            # ---- Temporal smoothing: require N consecutive frames ----
            self._obstacle_history.append(obstacle_cls)
            self._grass_history.append(grass_from_model or (grass_ratio >= grass_min))

            smoothed_obstacle_cls, smoothed_obstacle_conf = None, 0.0
            if len(self._obstacle_history) == self._obstacle_history.maxlen and \
               all(c == obstacle_cls and c is not None for c in self._obstacle_history):
                smoothed_obstacle_cls, smoothed_obstacle_conf = obstacle_cls, obstacle_conf

            smoothed_grass = (
                len(self._grass_history) == self._grass_history.maxlen
                and all(self._grass_history)
            )

            self._publish(annotated, detections, grass_ratio, smoothed_grass,
                           smoothed_obstacle_cls, smoothed_obstacle_conf, fps)

        cap.release()

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    @staticmethod
    def _is_obstacle(cls_name: str, mode: str, allow: set, exclude: set) -> bool:
        """broad: anything except obstacle_exclude_classes counts.
        list: only obstacle_allow_classes counts (old, narrower behavior)."""
        if mode == "list":
            return cls_name in allow
        return cls_name not in exclude

    @staticmethod
    def _green_ratio(frame) -> float:
        """Combined vegetation ratio: green (healthy) grass OR dry/brown/straw
        grass, using two separate HSV ranges. This is a rule-based fallback/
        supplement to the trained grass model — it can't distinguish grass
        from, say, a brown doormat, but it works immediately on seasonal
        color change without needing any additional training data, which a
        model-only approach cannot do until it's shown dry-grass examples."""
        h, w = frame.shape[:2]
        roi = frame[h // 2:, w // 4: 3 * w // 4]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

        # Healthy/green grass
        green_mask = cv2.inRange(hsv, np.array([30, 40, 40]), np.array([90, 255, 255]))
        # Dry/brown/straw grass — lower saturation, yellow-orange hue range
        dry_mask = cv2.inRange(hsv, np.array([15, 25, 60]), np.array([35, 180, 220]))

        combined = cv2.bitwise_or(green_mask, dry_mask)
        total_px = max(combined.shape[0] * combined.shape[1], 1)
        return round(float(cv2.countNonZero(combined) / total_px), 3)

    def _publish(self, frame, detections, grass_ratio, grass_detected, obstacle_cls, obstacle_conf, fps):
        _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
        result = DetectionResult(
            frame_jpg=buf.tobytes(),
            detections=detections,
            grass_ratio=grass_ratio,
            grass_detected=grass_detected,
            obstacle_class=obstacle_cls,
            obstacle_conf=obstacle_conf,
            fps=fps,
            timestamp=time.time(),
        )
        with self._lock:
            self._latest = result
