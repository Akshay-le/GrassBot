"""
HTTP REST API + MJPEG video stream (Section 2.2.5 of the report).
Serves the bundled web/control_app.html for browser-based control,
and doubles as a REST fallback for the Flutter app on networks
where MQTT isn't available (campus Wi-Fi that blocks arbitrary
ports, for example).

Endpoints
---------
GET  /                 -> control_app.html
GET  /video_feed       -> multipart/x-mixed-replace MJPEG stream
GET  /snapshot         -> single current JPEG frame
GET  /api/status       -> JSON RobotState snapshot
POST /api/command      -> {"cmd": "...", ...}  same command set as MQTT
"""
from __future__ import annotations

import os
import time

from flask import Flask, Response, jsonify, request, send_from_directory, make_response
from flask_cors import CORS

from grassbot.utils.logger import get_logger

log = get_logger("iot.http")

_WEB_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "web"
)


def create_app(controller) -> Flask:
    app = Flask(__name__, static_folder=_WEB_DIR)
    CORS(app)

    def gen_frames():
        while True:
            jpg = controller.latest_frame_jpg()
            if jpg is None:
                time.sleep(0.05)
                continue
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
            time.sleep(0.04)

    @app.route("/")
    def index():
        path = os.path.join(_WEB_DIR, "control_app.html")
        if os.path.exists(path):
            return send_from_directory(_WEB_DIR, "control_app.html")
        return "<h2>GrassBot server running. web/control_app.html not found.</h2>"

    @app.route("/video_feed")
    def video_feed():
        return Response(gen_frames(), mimetype="multipart/x-mixed-replace; boundary=frame")

    @app.route("/snapshot")
    def snapshot():
        jpg = controller.latest_frame_jpg()
        if jpg is None:
            return "No frame yet", 503
        resp = make_response(jpg)
        resp.headers["Content-Type"] = "image/jpeg"
        return resp

    @app.route("/api/status")
    def status():
        return jsonify(controller.snapshot())

    @app.route("/api/command", methods=["POST"])
    def command():
        data = request.get_json(silent=True) or {}
        cmd = str(data.get("cmd", "")).upper()

        if cmd == "START":
            controller.start_auto()
        elif cmd == "STOP":
            controller.stop()
        elif cmd == "MANUAL":
            controller.set_manual()
        elif cmd in ("FORWARD", "REVERSE", "LEFT", "RIGHT", "MOVE_STOP"):
            controller.manual_move("STOP" if cmd == "MOVE_STOP" else cmd)
        elif cmd == "SET_SPEED":
            controller.set_speed(int(data.get("value", 65)))
        elif cmd == "BLADE_ON":
            controller.manual_blade(True)
        elif cmd == "BLADE_OFF":
            controller.manual_blade(False)
        elif cmd == "CLEAR_ALERTS":
            controller.clear_alerts()
        elif cmd == "ESTOP":
            controller.emergency_stop()
        else:
            return jsonify({"ok": False, "error": f"unknown command '{cmd}'"}), 400

        return jsonify({"ok": True, "state": controller.snapshot()})

    return app


def run_api_server(controller, http_cfg: dict):
    app = create_app(controller)
    log.info(f"HTTP API listening on {http_cfg['host']}:{http_cfg['port']}")
    app.run(host=http_cfg["host"], port=http_cfg["port"], threaded=True, debug=False, use_reloader=False)
