# Finger Fruit Ninja

A webcam-controlled Fruit Ninja-style desktop game built with Python, Pygame, OpenCV, and MediaPipe hand tracking.

## Run on Live Server (Browser)

1. Open this folder in VS Code.
2. Right-click `index.html` and select **Open with Live Server** (or run `python -m http.server 5500` and open `http://localhost:5500`).
3. Slice fruits with your mouse/touch, or click **Enable Webcam** to slice with your index finger using MediaPipe Hands.

## Run Desktop Version (Python)

### Prerequisites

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
