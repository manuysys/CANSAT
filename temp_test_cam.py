#!/usr/bin/env python3
"""Test camera on Pi."""
"""
Test camera functionality on the Pi.
"""
from picamera2 import Picamera2
cam = Picamera2()
print("Configuring camera...")
cam.configure(cam.create_preview_configuration(main={"size": (640, 480)}))
cam.start()
print("Camera STARTED OK")
cam.capture_file("/tmp/test_capture.jpg")
print("Capture OK")
cam.stop()
print("Camera STOPPED OK")
print("\nAll camera tests passed!")
