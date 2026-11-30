# VisionGuide AI — Wearable Assistive Navigation System

Offline edge-AI assistive navigation device built on **Raspberry Pi 4** for visually impaired users, developed by **Rania Behiri** (`ran-b`) & **Eya Loudha** (`eyaloudha`) — L2-CS, ISI Tunis El Manar.

## Hardware Architecture
- **Compute:** Raspberry Pi 4 Model B
- **Vision:** USB Camera (`320×240` real-time capture)
- **IMU Sensor:** MPU-6050 (I2C `0x68` — SDA `GPIO 2`, SCL `GPIO 3`)
- **Tactile Controls & Feedback:** Start/Pause Button (`GPIO 24`), Describe/Shutdown Button (`GPIO 23`), Active Buzzer (`GPIO 25`)
- **Audio Output:** Offline TTS via `espeak-ng`

## Software Modules
- `main.py` — Application entry point, hardware callbacks, and IMU safety fusion
- `detection/object_detector.py` — YOLOv8n NCNN real-time obstacle inference (`256×256`)
- `position/position_estimator.py` — Spatial zone (Left / Center / Right) estimation
- `imu_monitor.py` — MPU-6050 downward tilt (stair/ground-scan) & fall impact detection
- `hardware_controls.py` — GPIO button debouncing, buzzer earcons, and safe shutdown
- `audio/voice_manager.py` — Non-blocking priority speech queue with atomic cooldown
- `interface/app_interface.py` — Local Tkinter status display
