# Improving the detection model — realistic roadmap

## First, the honest part

**No object-detection model reaches 100% accuracy, and nobody
selling one should claim it does** — including me. Every model has a
precision/recall trade-off: tune it too aggressive and it stops for
shadows and clumps of clover (false positives, annoying); tune it too
lax and it misses a real obstacle once in a while (false negatives,
dangerous). The honest engineering goal for a lawn robot is not
"100% accuracy" — it's **layered safety**, so that no single model's
mistake is the only thing standing between the blade and a hazard.
That's why this project already stacks three independent layers:

1. Vision (YOLO obstacle model)
2. Ultrasonic sensor (physical distance, works even if vision fails)
3. Temporal smoothing (a detection must persist for several frames
   before it's trusted — filters one-frame flicker in both directions)
4. Physical e-stop button + low-battery cutoff as hard backstops

Improving the *model* still matters a lot — it's what determines how
often layers 2–4 even need to intervene — but "advanced" here means
**better precision/recall on real data**, not an unattainable 100%.

## What I found in your uploaded `best.pt`

```
architecture : YOLOv8n-seg (nano, segmentation)
classes      : {0: 'grass', 1: 'no grass'}   <- only 2 classes, no obstacles at all
dataset      : Roboflow "Lawn-and-Grass-1"
epochs       : 50
mAP50 (box)  : 0.827
precision    : 0.919
recall       : 0.772   <- this is the number to worry about
```

That recall of ~77% means roughly **1 in 4 real grass regions goes
undetected** by this model alone. It also has **zero obstacle
classes** — it cannot recognize a person, pet, stone, or hose no
matter how it's tuned, because it was never trained on any. That's
not a flaw in what you built; a 2-class model trained for one job on
one small dataset is exactly what it looks like. It just means
"vision-based obstacle detection" needs a second model, which is why
`vision/detector.py` now runs your grass model *and* a general
obstacle model together (see the code comments there for why).

## What I upgraded right now (already in this package)

- Obstacle detection: `yolov8n.pt` (3.2M params) → `yolov8s.pt`
  (11.2M params, meaningfully better COCO accuracy, still real-time
  on a Pi 5 CPU). Downloaded and verified — see `models/yolov8s.pt`.
- Temporal smoothing (`min_consecutive_frames` in `config.yaml`):
  requires a detection to persist across several frames before it's
  trusted, cutting single-frame false positives/negatives on both
  models without retraining anything.
- Ensemble architecture in `vision/detector.py`: grass model and
  obstacle model run independently and their results are merged —
  a failure in one doesn't take down the other.

## What I can't do from here, and what actually gets you higher accuracy

I have no GPU and no access to image datasets in this environment —
only package registries (PyPI, GitHub releases), not general
internet. Real accuracy gains have to come from **your data and your
GPU** (Colab is free and enough for this). Concretely, in order of
impact:

### 1. More data, especially *your* lawn (biggest lever by far)
50 epochs on one small public dataset generalizes poorly to your
specific grass, lighting, and camera. Use `scripts/collect_frames.py`
(added in this update) to grab a few hundred real frames from the
Pi's camera across different times of day, then label them.

### 2. A combined class list, not two separate models forever
Once you have your own footage, label it with a proper obstacle
taxonomy for a lawn — not COCO's generic "person/dog" set, but the
things that actually show up on grass:

```
grass, no_grass, person, pet, stone, garden_hose, toy,
shoe, plant_pot, sprinkler_head, hole
```
Free tools: [Roboflow](https://roboflow.com) (also handles
augmentation/export) or [CVAT](https://cvat.ai) / `labelImg` if you'd
rather stay fully local.

### 3. A larger architecture + longer, regularized training
`train_advanced.py` in this folder trains `yolov8s-seg` (vs. your
`yolov8n-seg`) for 150 epochs with early stopping, mosaic/mixup
augmentation, and a proper train/val/test split — run it in Colab
with a T4/A100 GPU. Expect this to meaningfully lift recall above the
77% baseline, not reach 100%.

### 4. Validate honestly, then set thresholds from the confusion matrix
After training, look at the precision/recall curve YOLO exports
(`runs/segment/train/results.png`, `PR_curve.png`) and pick
`confidence_threshold` in `config.yaml` based on where *your* recall
actually is, not a hopeful guess.

Run `train_advanced.py`'s header comments for the exact Colab
workflow — it's written to be copy-pasted into a notebook cell.
