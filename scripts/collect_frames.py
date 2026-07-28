#!/usr/bin/env python3
"""
Collects real frames from the robot's own camera for building a
custom training dataset (Section 1, training/README.md). Run this on
the Pi while walking the robot's camera around your actual lawn —
different times of day, different obstacles placed in view (a
person, your pet, a hose, some stones, whatever your yard actually
has) — then upload the resulting images to Roboflow/CVAT for
labeling.

Usage:
    python scripts/collect_frames.py --interval 2 --out data/raw_frames
"""
import argparse
import os
import time

import cv2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--interval", type=float, default=2.0, help="seconds between captures")
    parser.add_argument("--out", type=str, default="data/raw_frames")
    parser.add_argument("--max-frames", type=int, default=1000)
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)
    cap = cv2.VideoCapture(args.camera_index)
    if not cap.isOpened():
        print(f"Could not open camera index {args.camera_index}")
        return

    print(f"Capturing every {args.interval}s to '{args.out}/' — Ctrl+C to stop.")
    print("Tip: walk the robot around the whole lawn, at different times of "
          "day, and deliberately place real obstacles (people, pets, hoses, "
          "stones, toys) in view for at least some frames.")

    count = 0
    try:
        while count < args.max_frames:
            ok, frame = cap.read()
            if not ok:
                print("Frame read failed, retrying...")
                time.sleep(0.5)
                continue

            filename = os.path.join(args.out, f"frame_{int(time.time() * 1000)}.jpg")
            cv2.imwrite(filename, frame)
            count += 1
            print(f"[{count}] saved {filename}")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        print(f"\nDone — {count} frames saved to '{args.out}/'. "
              f"Zip that folder and upload it to Roboflow/CVAT to label it.")


if __name__ == "__main__":
    main()
