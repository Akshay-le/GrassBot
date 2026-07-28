"""
Advanced GrassBot model training — run this in Google Colab with a
GPU runtime (Runtime -> Change runtime type -> T4 GPU is enough).

This is a genuine upgrade over the model you uploaded:
    yolov8n-seg, 50 epochs, 2 classes (grass/no_grass), recall 0.77
becomes:
    yolov8s-seg, 150 epochs w/ early stopping, richer augmentation,
    and (once you've labeled your own footage) a combined class list
    that includes real obstacles instead of relying on a second
    generic model.

It will NOT produce a "100% accuracy" model — see training/README.md
for why that's not a real target — but it will meaningfully improve
recall and add obstacle awareness to a single model if you follow
step 2 below.

------------------------------------------------------------------
HOW TO RUN
------------------------------------------------------------------
1. In Colab: !pip install ultralytics roboflow
2. Get your dataset:
     (a) Quickest: re-download the same public dataset your current
         best.pt was trained on (Roboflow project "Lawn-and-Grass-1")
         and just get the architecture/epoch/augmentation upgrade.
     (b) Better: export a Roboflow project that merges that dataset
         with your own labeled obstacle photos (see
         scripts/collect_frames.py to gather them from the Pi first).
   Either way, Roboflow gives you a `data.yaml` + image/label folders
   — set DATA_YAML below to its path.
3. Run this script (or paste it into a Colab cell).
4. Download runs/segment/grassbot_advanced/weights/best.pt and drop
   it into models/best.pt on the Pi.
------------------------------------------------------------------
"""
from ultralytics import YOLO

# =========================== CONFIG ===============================
DATA_YAML = "/content/datasets/Lawn-and-Grass-1/data.yaml"  # <- set this
BASE_MODEL = "yolov8s-seg.pt"     # upgraded from yolov8n-seg.pt
EPOCHS = 150
IMG_SIZE = 640
BATCH = 16
PATIENCE = 25                     # early stopping if no val improvement
PROJECT = "runs/segment"
RUN_NAME = "grassbot_advanced"
# ====================================================================


def main():
    model = YOLO(BASE_MODEL)  # transfer learning from COCO-pretrained weights

    model.train(
        data=DATA_YAML,
        epochs=EPOCHS,
        imgsz=IMG_SIZE,
        batch=BATCH,
        patience=PATIENCE,
        project=PROJECT,
        name=RUN_NAME,

        # ---- Augmentation: makes the model robust to real-world
        # lighting/angle variation instead of memorizing the training set ----
        hsv_h=0.015, hsv_s=0.7, hsv_v=0.4,   # color/lighting jitter
        degrees=10.0,                          # small rotation (camera tilt)
        translate=0.1,
        scale=0.5,                             # scale jitter (distance variation)
        shear=2.0,
        flipud=0.0,                            # grass has no meaningful "upside down"
        fliplr=0.5,
        mosaic=1.0,                            # combine 4 images per batch
        mixup=0.1,

        # ---- Regularization ----
        dropout=0.1,
        weight_decay=0.0005,
        cos_lr=True,                           # cosine LR schedule

        val=True,
        plots=True,                            # saves PR curve, confusion matrix, etc.
        save=True,
        seed=42,
    )

    # Validate on the held-out set and print the numbers that actually
    # matter (compare these to the 0.827 mAP50 / 0.772 recall baseline
    # from your uploaded best.pt).
    metrics = model.val()
    print("\n" + "=" * 60)
    print("VALIDATION RESULTS — compare against your previous model:")
    print(f"  mAP50:     {metrics.box.map50:.3f}")
    print(f"  mAP50-95:  {metrics.box.map:.3f}")
    print(f"  precision: {metrics.box.mp:.3f}")
    print(f"  recall:    {metrics.box.mr:.3f}")
    print("=" * 60)
    print(f"\nBest weights: {PROJECT}/{RUN_NAME}/weights/best.pt")
    print("Download that file and place it at models/best.pt on the Pi.")


if __name__ == "__main__":
    main()
