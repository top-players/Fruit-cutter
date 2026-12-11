# Finger Fruit Ninja

A webcam-controlled Fruit Ninja-style desktop game built with Python, Pygame, OpenCV, and MediaPipe hand tracking.

## Prerequisites

- Python 3.10+ (tested on Python 3.11)
- A webcam (optional if MediaPipe is unavailable; check in-game fallback/controls)

## Setup & Run

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the game
python fingerfruitninja.py
```

On first run with MediaPipe Tasks API, `hand_landmarker.task` is downloaded automatically into the project directory (ignored by Git), and `best_score.txt` is created locally to store your high score.
