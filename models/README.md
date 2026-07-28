# Models directory

- `best.pt` / `best_ncnn_model/` — your custom-trained grass/no-grass
  model, in PyTorch and NCNN (Pi-optimized) formats. `config.yaml`
  uses the NCNN version by default on the Pi.
- `yolov8s.pt` / `yolov8s_ncnn_model/` — general obstacle detector,
  same story.
- `yolov8n.pt` — smaller fallback, used only if the above are missing.

Re-export NCNN yourself (recommended if you retrain `best.pt`, or want
to be sure the export matches your exact Pi's toolchain):
```bash
python scripts/export_ncnn.py
```

