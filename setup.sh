#!/usr/bin/env bash
# ============================================================
#  GrassBot — Raspberry Pi 5 setup script
#  Run once after unzipping the project onto the Pi:
#      chmod +x setup.sh && ./setup.sh
# ============================================================
set -e

echo "=============================================="
echo " GrassBot setup — Raspberry Pi 5"
echo "=============================================="

echo "[1/5] Updating apt and installing system packages..."
sudo apt-get update
sudo apt-get install -y \
    python3-pip python3-venv python3-dev \
    libatlas-base-dev libjpeg-dev libopenjp2-7 libtiff6 \
    i2c-tools libcamera-apps v4l-utils

echo "[2/5] Enabling I2C (for the ADS1115 battery/solar ADC)..."
sudo raspi-config nonint do_i2c 0 || echo "  (raspi-config not available — enable I2C manually if needed)"

echo "[3/5] Creating Python virtual environment (.venv)..."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip wheel

echo "[4/5] Installing Python dependencies..."
pip install -r requirements.txt

echo "[5/5] Installing grassbot package in editable mode..."
pip install -e .

echo ""
echo "=============================================="
echo " Setup complete."
echo ""
echo " Next steps:"
echo "   1. Wire the hardware per README.md and edit config.yaml"
echo "      if your GPIO pins differ from the defaults."
echo "   2. Copy your trained model to models/best.pt"
echo "      (or leave it out to run on the bundled yolov8n.pt demo model)."
echo "   3. Test the camera:   .venv/bin/python scripts/test_camera.py"
echo "   4. Run the robot:     .venv/bin/python -m grassbot.main"
echo "   5. Optional — run on boot: sudo cp grassbot.service"
echo "      /etc/systemd/system/ && sudo systemctl enable --now grassbot"
echo "=============================================="
