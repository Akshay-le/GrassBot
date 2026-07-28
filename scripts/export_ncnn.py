#!/usr/bin/env python3
"""
Exports both vision models to NCNN format — Ultralytics' officially
recommended format for fastest CPU inference on ARM devices like the
Raspberry Pi 5 (docs.ultralytics.com/guides/raspberry-pi).

This project ships pre-exported NCNN models (models/best_ncnn_model,
models/yolov8s_ncnn_model), but NCNN export can be architecture-
sensitive — if you retrain best.pt or want to be certain the export
matches your exact Pi 5's toolchain, re-run this ON the Pi itself.

Usage:
    python scripts/export_ncnn.py
"""
from ultralytics import YOLO


def export(pt_path: str, task: str, imgsz: int = 320):
    print(f"Exporting {pt_path} (task={task}, imgsz={imgsz})...")
    model = YOLO(pt_path)
    out_path = model.export(format="ncnn", imgsz=imgsz)
    print(f"  -> {out_path}\n")
    return out_path


def main():
    # NOTE: custom-trained segmentation models lose task metadata on NCNN
    # export — the detector already handles this (forces task="segment"
    # when loading a *_ncnn_model folder), but keep the note here too in
    # case you use the exported folder outside this project.
    export("models/best.pt", task="segment")
    export("models/yolov8s.pt", task="detect")

    print("Done. Point config.yaml's vision.model_path / obstacle_model_path")
    print("at the resulting *_ncnn_model folders to use them.")


if __name__ == "__main__":
    main()
