#!/usr/bin/env python3
"""
Quick standalone check that the USB webcam attached to the Pi is
readable by OpenCV, before running the full GrassBot stack.

Usage:
    python scripts/test_camera.py [camera_index]
"""
import sys
import cv2

def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    print(f"Opening camera index {index} ...")
    cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        print("FAILED: could not open camera. Check `v4l2-ctl --list-devices` "
              "and try a different index.")
        sys.exit(1)

    ok, frame = cap.read()
    if not ok:
        print("FAILED: camera opened but no frame was read.")
        sys.exit(1)

    print(f"OK: frame captured, shape={frame.shape}")
    cv2.imwrite("camera_test_frame.jpg", frame)
    print("Saved camera_test_frame.jpg — inspect it to confirm framing/focus.")
    cap.release()


if __name__ == "__main__":
    main()
