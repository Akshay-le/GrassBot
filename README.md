# GrassBot — IoT-Based Solar-Assisted Grass Cutting Robot with Vision-Based Obstacle Detection

Production build for **Raspberry Pi 5**, implementing every functional
requirement in Section 2.2 of the project report:

| Report section | Implemented by |
|---|---|
| 2.2.1 Solar Power Generation & Management | `hardware/power_monitor.py` |
| 2.2.2 Obstacle Detection & Avoidance | `vision/detector.py` (YOLOv8) + `hardware/ultrasonic_sensor.py` |
| 2.2.3 Autonomous Zig-Zag Navigation | `navigation/zigzag_planner.py` |
| 2.2.4 Motor Control & Movement | `hardware/motor_controller.py` (L298N) |
| 2.2.5 IoT-Based Monitoring & Control | `iot/mqtt_client.py` + `iot/api_server.py` |
| 2.2.6 Grass Cutting Mechanism | `hardware/blade_controller.py` (relay) |
| 2.2.7 Safety & Protection Mechanisms | `hardware/emergency_stop.py` + `control/robot_controller.py` |
| 2.2.8 System Initialization & Control Logic | `main.py` + `control/robot_controller.py` |

This package replaces the earlier Windows-only demo server in your
original repo (`detection_server.py`) with a modular system that
actually drives motors and a blade relay on the Pi, runs a real
structured zig-zag coverage algorithm instead of nothing, and speaks
both HTTP and MQTT for your Flutter app — while keeping your existing
`control_app.html` UI working almost unchanged.

---

## 1. Vision models — how obstacle detection actually works

`vision/detector.py` runs **two models together**, not one:

- `models/best.pt` — your custom-trained grass/no-grass segmentation
  model (YOLOv8n-seg, 50 epochs, Roboflow "Lawn-and-Grass-1" dataset,
  mAP50 0.83 / recall 0.77). Its only job is deciding whether the
  blade should engage.
- `models/yolov8s.pt` — general-purpose obstacle detector (upgraded
  from the nano variant for better accuracy), responsible for
  recognizing people/animals/etc. in `config.yaml -> danger_classes`.

Neither model claims 100% accuracy, and no real detector does — see
`training/README.md` for what the current numbers mean, why a second
model is necessary (your grass model has never seen a person or a
dog, so it can't recognize one), and the real path to improving both
further: `scripts/collect_frames.py` gathers your own lawn footage,
and `training/train_advanced.py` retrains a stronger, combined model
in Colab once you've labeled it. Detections from both models are also
passed through temporal smoothing (`min_consecutive_frames`) before
being trusted, which filters out a meaningful share of single-frame
false positives/negatives without retraining anything.

**Seasonal/dry grass:** `vision/detector.py`'s `_green_ratio()` check
now covers two HSV color ranges — healthy green *and* dry/brown/straw
grass — as a rule-based supplement that works immediately without any
retraining. It can't tell dry grass from a brown doormat, but it
correctly stops treating dry grass as "no grass" the way a
green-only check would.

**What's actually detectable right now vs. what needs your own data:**

| Report-mentioned object | Detectable today? | Why |
|---|---|---|
| Person, dog, cat, bird, and any of the other 80 COCO classes (bicycle, chair, bottle, backpack, etc.) | Yes — `yolov8s`, **broad mode by default** | `obstacle_detection_mode: "broad"` in config.yaml treats any recognized object as an obstacle (except a short exclude-list of irrelevant classes like `airplane`/`kite`), not just a curated animal list — this is what actually satisfies "detect all objects," since COCO's 80 classes cover far more than animals. Switch to `"list"` mode + `obstacle_allow_classes` if you want the older, narrower, fewer-false-stops behavior. |
| Grass (green) | Yes — `best.pt`/HSV | Both signals OR'd together — see below |
| Grass (dry/brown) | Yes — HSV only | Rule-based color range, not model-trained |
| Stone, garden hose, toy, sprinkler head | **No** | Not COCO classes — no pretrained model anywhere recognizes these without custom training on your own labeled photos |

**On your `best.pt`'s grass detection specifically:** if you've tested it and seen the "grass" class never fire even on clearly green frames (a real, confirmed failure mode — not every custom-trained model generalizes well from a small dataset), that's exactly why `grass_detected` is computed as `model_says_grass OR hsv_ratio_high_enough`, not from the model alone. I traced this at runtime with the model forced to always output "no grass": the HSV signal alone still correctly drove `grass_detected = True` within a few seconds (the delay was NCNN's one-time model-load warm-up, not a logic bug). Practically: even a completely non-functional grass model does not stop the blade from engaging on real grass in this project, because it was never the sole source of truth.

---

## 2. Hardware wiring (Raspberry Pi 5, BCM pin numbers)

Defaults live in `config.yaml` — edit them there if your wiring
differs; nothing is hard-coded in the Python.

| Component | Pi 5 GPIO (BCM) | Notes |
|---|---|---|
| Left motor IN1 / IN2 / ENA (PWM) | 17 / 27 / 18 | L298N channel A |
| Right motor IN3 / IN4 / ENB (PWM) | 22 / 23 / 13 | L298N channel B |
| Blade relay | 24 | Active-high relay module -> blade motor |
| Ultrasonic TRIG / ECHO | 5 / 6 | HC-SR04 — use a voltage divider on ECHO (5V -> 3.3V) |
| Emergency-stop button | 26 | Active-low, internal pull-up, momentary NC/NO to GND |
| Status LED (optional) | 21 | |
| Battery ADC | I2C (SDA/SCL) | ADS1115 @ address `0x48`, channel 0 |
| Solar panel ADC | I2C (SDA/SCL) | ADS1115 @ address `0x48`, channel 1 |
| USB webcam | any USB port | `cv2.VideoCapture(0)` — the "web cam" you already have wired to the Pi |

L298N and the Pi share a **common ground**. Motor supply (6–12V from
the battery/boost converter) goes to the L298N's power terminals, not
the Pi's 5V rail.

---

## 3. Installation on the Pi 5

```bash
unzip grassbot.zip
cd grassbot
chmod +x setup.sh
./setup.sh
```

`setup.sh` installs system packages, enables I2C, creates a
`.venv`, installs `requirements.txt`, and installs the `grassbot`
package itself (`pip install -e .`).

**Add your trained model:** copy your custom-trained `best.pt`
(Section 2.4 — trained in Google Colab with YOLOv8 on a `grass` +
obstacle dataset) into `models/best.pt`. Until you do, the system
runs on the bundled generic `yolov8n.pt` (COCO classes only, no
`grass` class, but everything else — motors, navigation, IoT — still
works so you can test end-to-end immediately).

**Sanity-check hardware before first autonomous run:**
```bash
.venv/bin/python scripts/test_camera.py
.venv/bin/python scripts/calibrate_motors.py
```

**Run it:**
```bash
.venv/bin/python -m grassbot.main
```

**Run on boot (optional):**
```bash
sudo cp grassbot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now grassbot
journalctl -u grassbot -f     # view logs
```

---

## 4. Control surfaces

The robot starts in `STOPPED` mode on boot and waits for an explicit
`START` command — it will not move or spin the blade on its own.

### 3.1 Browser (bundled control_app.html)
Open `http://<pi-ip>:5000` from any device on the same network. This
is your existing UI, repointed at `/api/status` and `/api/command`.

### 3.2 REST API (for the Flutter app, or anything else)
Base URL: `http://<pi-ip>:5000`

- `GET /api/status` → JSON snapshot (mode, direction, blade_on,
  battery, obstacle, nav_state, row progress, alerts, live
  detections, …) — poll this every ~1s.
- `POST /api/command` with JSON body `{"cmd": "..."}`:

  | cmd | extra fields | effect |
  |---|---|---|
  | `START` | | switch to AUTO, begin zig-zag mowing |
  | `STOP` | | stop motors + blade, mode -> STOPPED |
  | `MANUAL` | | switch to MANUAL (app drives it) |
  | `FORWARD` / `REVERSE` / `LEFT` / `RIGHT` | | move (MANUAL mode only) |
  | `MOVE_STOP` | | stop moving (stay in MANUAL) |
  | `BLADE_ON` / `BLADE_OFF` | | manual blade control |
  | `SET_SPEED` | `value`: 0-100 | set manual drive speed |
  | `CLEAR_ALERTS` | | clear the alert log |
  | `ESTOP` | | software emergency stop |

- `GET /video_feed` — MJPEG live annotated video stream (embed as an
  `<img>` src in Flutter via a WebView, or use `GET /snapshot` to
  pull single JPEG frames for a native `Image.network` widget).

### 3.3 MQTT (recommended for the Flutter app)
Point `config.yaml -> iot.mqtt.broker_host` at your broker (run
Mosquitto locally on the Pi, or use a cloud broker like HiveMQ Cloud
if the app needs to reach the robot off your home network).

- Subscribe: `grassbot/status` — same JSON payload as `/api/status`,
  published every `publish_interval_seconds`.
- Publish: `grassbot/cmd` — same command set as the REST API, e.g.
  `{"cmd": "START"}` or `{"cmd": "MOVE", "direction": "FORWARD"}`.

---

## 5. Tuning the zig-zag coverage

`config.yaml -> navigation` controls the mowing pattern:

```yaml
navigation:
  row_length_seconds: 8.0     # how long each straight row runs
  turn_duration_seconds: 1.6  # time to complete a 90° turn
  total_rows: 12              # rows per full lawn pass
```

This is a **time-based** dead-reckoning implementation, matching the
"structured zig-zag grid navigation" described in the report. Time
per row is a reasonable proxy for distance at a fixed motor duty
cycle, but it will drift on slopes or long runtimes. For higher
accuracy later, swap wheel encoders in and replace the timer checks
in `navigation/zigzag_planner.py` with tick counts — the rest of the
system (motors, vision, IoT) doesn't need to change.

---

## 6. Real-time performance — why it's laggy by default, and how to fix it

Running two YOLO models per frame on a CPU (no GPU) is genuinely
expensive. Measured on a mid-range CPU with `models/yolov8s.pt`
alone:

| `inference_size` | ms/frame | approx. fps (this model alone) |
|---|---|---|
| 640 (default before tuning) | 281 ms | 3.6 fps |
| 320 | 76 ms | 13.1 fps |
| 256 | 47 ms | 21.4 fps |

That's *one* of the two models — your grass model adds more on top,
which is why the untuned default felt like 1-2 fps end-to-end. Two
settings in `config.yaml -> vision` fix this without touching code:

```yaml
vision:
  inference_size: 320               # was implicitly 640 — biggest single lever
  obstacle_infer_every_n_frames: 3  # only run the heavier obstacle model
                                     # every Nth frame; grass model still
                                     # runs every frame (it's lighter)
```

Push `inference_size` down to `256` and `obstacle_infer_every_n_frames`
up to `5`+ if it's still laggy on your hardware — there's no
correctness penalty for going lower here beyond slightly reduced
detection accuracy on small/distant objects, which matters little for
a slow-moving mower with an ultrasonic backstop.

**Why this doesn't compromise safety:** the control loop (motor
decisions) runs in its own thread at `system.loop_hz` and reads
whatever detection result is currently cached — it never blocks on
vision. The ultrasonic sensor (`hardware/ultrasonic_sensor.py`) is a
fully independent, ~50ms-latency safety layer regardless of how fast
vision runs. Slower vision means slower *recognition of what* the
obstacle is, not a slower physical stop.

**On the Pi 5 itself — NCNN export (now the default):**
This project now ships pre-exported NCNN models
(`models/best_ncnn_model`, `models/yolov8s_ncnn_model`) and
`config.yaml` points at them by default. NCNN is Ultralytics' own
recommended format specifically for ARM CPUs like the Pi 5's
Cortex-A76 — [their Raspberry Pi deployment
guide](https://docs.ultralytics.com/guides/raspberry-pi) states it
"delivers the best inference performance on Raspberry Pi devices
because it is highly optimized for mobile/embedded platforms."

**Honesty check on that claim:** I benchmarked NCNN vs. PyTorch on
the machine available to me, which is x86, not ARM — NCNN was
*not* faster there (104ms vs 87ms/frame), which is expected and
consistent with NCNN's advantage being ARM-specific, not universal.
I do not have a Pi 5 to verify the actual ARM speedup number myself,
so I'm not going to invent one. What I can tell you: it's real per
Ultralytics' own documentation and widely reported by their users,
but confirm it on your actual hardware before relying on it —
`scripts/export_ncnn.py` re-exports both models if you want to
regenerate them on-device for best compatibility.

If NCNN turns out not to help on your specific Pi 5, switch back to
plain PyTorch weights by editing `config.yaml`:
```yaml
vision:
  model_path: "models/best.pt"
  obstacle_model_path: "models/yolov8s.pt"
```

**On your laptop specifically:** use the plain `.pt` files, not the
NCNN folders — NCNN has no advantage on x86 and added a small
overhead in testing. `config.yaml` documents both options inline.

If after all of this it's still not fast enough once it's actually
on the robot, the remaining real levers are hardware acceleration
(Coral USB Accelerator, Hailo-8 AI HAT) or a smaller/nano-only model
— not something achievable through configuration alone.

---

## 7. Safety behaviour

- **Vision obstacle** (person/animal/etc. in `danger_classes`) *or*
  **ultrasonic reading below `obstacle_stop_distance_cm`** → immediate
  stop, reverse, turn away, resume the row (Section 2.2.2/2.2.7).
- **Physical e-stop button press** → instant full stop of motors and
  blade, mode forced to STOPPED, until cleared.
- **Critical battery voltage** (`battery_critical_v` in config) →
  automatic full shutdown of motors and blade (Section 2.2.1/2.2.7).
- **Low battery** (`battery_low_v`) → surfaced as a status flag/alert
  so the Flutter app can warn the user before it hits critical.

---

## 8. Project layout

```
grassbot/
├── config.yaml                 # all pins, thresholds, network settings
├── requirements.txt
├── pyproject.toml / setup.sh / grassbot.service
├── models/                     # best.pt (yours) + yolov8s.pt (obstacles) + yolov8n.pt (fallback)
├── web/control_app.html        # browser control UI
├── scripts/                    # test_camera.py, calibrate_motors.py, collect_frames.py
├── training/                   # README.md + train_advanced.py — retrain best.pt in Colab
├── tests/                      # pytest — pure-logic tests, no hardware needed
└── src/grassbot/
    ├── main.py                 # entry point
    ├── config.py                # YAML loader
    ├── hardware/                # motors, blade relay, ultrasonic, power, e-stop
    ├── vision/                  # two-model ensemble detector + HSV grass-ratio check
    ├── navigation/               # zig-zag grid planner (state machine)
    ├── control/                  # robot_controller.py — orchestrates everything
    └── iot/                       # MQTT client + Flask REST/video API
```

Run the test suite any time (no Pi/hardware needed — everything under
`hardware/` auto-falls-back to a simulation mode when GPIO libraries
aren't present):

```bash
pip install pytest
pytest tests/ -v
```

---

## 9. Known limitations / next steps

- Row navigation is time-based, not encoder- or GPS-based — see
  Section 4 above.
- The bundled `yolov8n.pt` has no `grass` class; train and drop in
  `best.pt` for real grass-vs-non-grass decisions (currently the HSV
  green-ratio check alone drives blade engagement until you do).
- `config.yaml -> power.use_ads1115: false` if you haven't wired the
  ADC yet — the system will run on simulated battery values so you
  can still test navigation/vision/IoT.
- MQTT username/password and TLS aren't configured by default; add
  them under `iot.mqtt` if your broker requires auth.
