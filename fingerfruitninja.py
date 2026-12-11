import math
import os
import random
import sys
import threading
import time
import urllib.request

import cv2
import numpy as np
import pygame

try:
    import mediapipe as mp
    HAS_MP = True
except ImportError:
    HAS_MP = False


# ==============================================================================
# CONFIGURATION & PALETTE
# ==============================================================================
FPS = 60
FIXED_DT = 1.0 / 120.0
ROUND_DURATION = 60.0
COMBO_WINDOW = 0.36
BOMB_PENALTY = 25
TARGET_SCORE_CELEBRATION = 1000
PREVIEW_WIDTH = 280
PREVIEW_MARGIN = 18
TRAIL_MAX_AGE = 0.24
TRAIL_MAX_POINTS = 44
ROTATION_STEPS = 72  # 5-degree pre-baked steps for smooth, fast rotation

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BEST_SCORE_FILE = os.path.join(BASE_DIR, "best_score.txt")

BG_TOP = (16, 11, 30)
BG_BOTTOM = (42, 16, 54)
ACCENT_NEON = (0, 245, 212)
ACCENT_PINK = (255, 64, 129)
ACCENT_GOLD = (255, 210, 63)
ACCENT_RED = (255, 52, 68)
TEXT_WHITE = (248, 250, 252)
TEXT_MUTED = (180, 188, 210)

ITEM_SPECS = [
    {
        "name": "Watermelon",
        "kind": "fruit",
        "shape": "watermelon",
        "radius": 64,
        "outer": (28, 138, 52),
        "stripe": (13, 74, 28),
        "rind": (214, 242, 192),
        "flesh": (246, 52, 86),
        "juice": (246, 52, 86),
        "seed": (28, 20, 24),
        "points": 15,
    },
    {
        "name": "Orange",
        "kind": "fruit",
        "shape": "orange",
        "radius": 50,
        "outer": (245, 122, 18),
        "stripe": (212, 88, 10),
        "rind": (255, 204, 132),
        "flesh": (255, 148, 32),
        "juice": (255, 155, 38),
        "seed": (255, 242, 205),
        "points": 10,
    },
    {
        "name": "Strawberry",
        "kind": "fruit",
        "shape": "strawberry",
        "radius": 50,
        "outer": (224, 24, 58),
        "stripe": (162, 12, 38),
        "rind": (255, 140, 155),
        "flesh": (255, 118, 134),
        "juice": (224, 24, 58),
        "seed": (255, 224, 96),
        "points": 15,
    },
    {
        "name": "Green Apple",
        "kind": "fruit",
        "shape": "apple",
        "radius": 52,
        "outer": (108, 198, 40),
        "stripe": (72, 150, 22),
        "rind": (232, 250, 194),
        "flesh": (244, 248, 212),
        "juice": (138, 214, 48),
        "seed": (62, 34, 18),
        "points": 10,
    },
    {
        "name": "Dragonfruit",
        "kind": "fruit",
        "shape": "dragonfruit",
        "radius": 56,
        "outer": (228, 38, 128),
        "stripe": (175, 22, 98),
        "rind": (252, 182, 214),
        "flesh": (248, 246, 252),
        "juice": (228, 38, 128),
        "seed": (28, 24, 34),
        "points": 20,
    },
    {
        "name": "Carrot",
        "kind": "vegetable",
        "shape": "carrot",
        "radius": 56,
        "outer": (252, 112, 16),
        "stripe": (205, 76, 8),
        "rind": (255, 182, 102),
        "flesh": (255, 136, 38),
        "juice": (252, 122, 22),
        "seed": (235, 92, 12),
        "points": 10,
    },
    {
        "name": "Tomato",
        "kind": "vegetable",
        "shape": "tomato",
        "radius": 49,
        "outer": (232, 46, 36),
        "stripe": (178, 26, 20),
        "rind": (255, 130, 114),
        "flesh": (248, 72, 54),
        "juice": (232, 46, 36),
        "seed": (255, 216, 92),
        "points": 10,
    },
    {
        "name": "Bell Pepper",
        "kind": "vegetable",
        "shape": "pepper",
        "radius": 54,
        "outer": (242, 190, 18),
        "stripe": (196, 142, 8),
        "rind": (255, 236, 138),
        "flesh": (255, 214, 62),
        "juice": (242, 190, 18),
        "seed": (252, 246, 212),
        "points": 15,
    },
]

BOMB_SPEC = {
    "name": "Bomb",
    "kind": "bomb",
    "shape": "bomb",
    "radius": 48,
    "outer": (32, 34, 44),
    "stripe": (16, 18, 26),
    "rind": (255, 90, 70),
    "flesh": (255, 210, 63),
    "juice": (255, 90, 50),
    "seed": (255, 240, 180),
    "points": -BOMB_PENALTY,
}


# ==============================================================================
# BEST SCORE PERSISTENCE
# ==============================================================================
def load_best_score() -> int:
    try:
        if os.path.exists(BEST_SCORE_FILE):
            with open(BEST_SCORE_FILE, "r", encoding="utf-8") as f:
                return max(0, int(f.read().strip() or "0"))
    except Exception:
        pass
    return 0


def save_best_score(best_score: int):
    try:
        with open(BEST_SCORE_FILE, "w", encoding="utf-8") as f:
            f.write(str(max(0, int(best_score))))
    except Exception:
        pass


# ==============================================================================
# VELOCITY-ADAPTIVE POINTER SMOOTHER
# ==============================================================================
class SmoothPointer:
    """
    Smooths slow hand jitter while keeping fast slashes responsive, and
    dampens tiny sub-jitter micro-movements (< 1.5 px).
    """

    def __init__(
        self,
        min_alpha: float = 0.15,
        max_alpha: float = 0.94,
        speed_ref: float = 1850.0,
        deadzone_px: float = 1.4,
    ):
        self.min_alpha = min_alpha
        self.max_alpha = max_alpha
        self.speed_ref = speed_ref
        self.deadzone_px = deadzone_px
        self.x = None
        self.y = None
        self.last_t = None

    def reset(self):
        self.x = None
        self.y = None
        self.last_t = None

    def update(self, raw_pos, now: float):
        if raw_pos is None:
            self.reset()
            return None

        rx, ry = float(raw_pos[0]), float(raw_pos[1])
        if self.x is None or self.y is None or self.last_t is None:
            self.x, self.y, self.last_t = rx, ry, now
            return (self.x, self.y)

        dt = max(1e-4, min(0.1, now - self.last_t))
        dx = rx - self.x
        dy = ry - self.y
        dist = math.hypot(dx, dy)
        speed = dist / dt

        # Ignore sub-pixel landmark flutter when holding the finger still
        if dist < self.deadzone_px and speed < 140.0:
            self.last_t = now
            return (self.x, self.y)

        t = min(1.0, speed / self.speed_ref)
        smooth_t = t * t * (3.0 - 2.0 * t)
        base_alpha = self.min_alpha + (self.max_alpha - self.min_alpha) * smooth_t

        # Time-step normalized exponential smoothing for consistent feel across frame rates
        alpha = 1.0 - ((1.0 - base_alpha) ** (dt * 60.0))
        alpha = max(0.04, min(0.98, alpha))

        self.x += alpha * dx
        self.y += alpha * dy
        self.last_t = now
        return (self.x, self.y)


def lerp_angle(current_rad: float, target_rad: float, factor: float) -> float:
    """Shortest-path angular interpolation so the sword turns smoothly."""
    diff = (target_rad - current_rad + math.pi) % math.tau - math.pi
    return current_rad + diff * max(0.0, min(1.0, factor))


# ==============================================================================
# ASYNC HAND TRACKER (NON-BLOCKING BACKGROUND THREAD)
# ==============================================================================
class AsyncIndexFingerTracker:
    MODEL_URL = (
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/1/hand_landmarker.task"
    )
    MODEL_PATH = os.path.join(BASE_DIR, "hand_landmarker.task")

    def __init__(self, camera_index: int = 0):
        self.cap = None
        self.camera_ready = False
        self.backend = "none"
        self.hands_sol = None
        self.landmarker_task = None
        self.mp_image_cls = None
        self._task_timestamp_ms = 0

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._latest_frame = None
        self._latest_tip = None
        self._worker_thread = None

        self._init_camera(camera_index)
        if self.camera_ready and HAS_MP:
            self._init_mediapipe()

        if self.camera_ready:
            self._worker_thread = threading.Thread(target=self._capture_loop, daemon=True)
            self._worker_thread.start()

    def _init_camera(self, camera_index: int):
        for idx in [camera_index, 0, 1, 2]:
            cap = cv2.VideoCapture(idx)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                cap.set(cv2.CAP_PROP_FPS, FPS)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ret, frame = cap.read()
                if ret and frame is not None and frame.size > 0:
                    self.cap = cap
                    self.camera_ready = True
                    return
            cap.release()

    def _init_mediapipe(self):
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            try:
                self.hands_sol = mp.solutions.hands.Hands(
                    static_image_mode=False,
                    max_num_hands=1,
                    model_complexity=0,
                    min_detection_confidence=0.6,
                    min_tracking_confidence=0.5,
                )
                self.backend = "solutions"
                return
            except Exception:
                self.hands_sol = None

        try:
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision as mp_vision

            if not os.path.exists(self.MODEL_PATH):
                urllib.request.urlretrieve(self.MODEL_URL, self.MODEL_PATH)

            base_options = mp_python.BaseOptions(model_asset_path=self.MODEL_PATH)
            options = mp_vision.HandLandmarkerOptions(
                base_options=base_options,
                running_mode=mp_vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=0.6,
                min_hand_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self.landmarker_task = mp_vision.HandLandmarker.create_from_options(options)
            self.mp_image_cls = mp.Image
            self.backend = "tasks"
        except Exception:
            self.backend = "none"

    def _detect_index_tip(self, bgr_frame):
        if bgr_frame is None or self.backend == "none":
            return None

        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        if self.backend == "solutions" and self.hands_sol is not None:
            results = self.hands_sol.process(rgb)
            if results.multi_hand_landmarks:
                tip = results.multi_hand_landmarks[0].landmark[8]
                return (float(tip.x), float(tip.y))
            return None

        if self.backend == "tasks" and self.landmarker_task is not None:
            mp_img = self.mp_image_cls(image_format=mp.ImageFormat.SRGB, data=rgb)
            self._task_timestamp_ms += int(1000 / FPS)
            res = self.landmarker_task.detect_for_video(mp_img, self._task_timestamp_ms)
            if res.hand_landmarks and len(res.hand_landmarks) > 0:
                tip = res.hand_landmarks[0][8]
                return (float(tip.x), float(tip.y))
            return None

        return None

    def _capture_loop(self):
        while not self._stop_event.is_set() and self.cap is not None:
            ret, frame = self.cap.read()
            if not ret or frame is None or frame.size == 0:
                time.sleep(0.005)
                continue
            mirrored = cv2.flip(frame, 1)
            tip = self._detect_index_tip(mirrored)
            with self._lock:
                self._latest_frame = mirrored
                self._latest_tip = tip

    def get_latest(self):
        with self._lock:
            return self._latest_frame, self._latest_tip

    def close(self):
        self._stop_event.set()
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=0.5)
        if self.hands_sol is not None:
            self.hands_sol.close()
        if self.landmarker_task is not None:
            self.landmarker_task.close()
        if self.cap is not None:
            self.cap.release()


# ==============================================================================
# REALISTIC SHADING & PRE-ROTATED SPRITE BANK
# ==============================================================================
def shade_color(color: tuple, factor: float) -> tuple:
    return tuple(max(0, min(255, int(c * factor))) for c in color)


def _silhouette_points(shape: str, cx: float, cy: float, r: float):
    if shape == "carrot":
        return [
            (cx - r * 0.56, cy - r * 0.78),
            (cx + r * 0.56, cy - r * 0.78),
            (cx + r * 0.24, cy + r * 0.25),
            (cx, cy + r * 0.96),
            (cx - r * 0.24, cy + r * 0.25),
        ]
    if shape == "strawberry":
        pts = []
        steps = 26
        for i in range(steps):
            t = i / steps
            ang = -math.pi * 0.85 + t * (math.pi * 1.70)
            y_norm = math.sin(ang)
            x_taper = 1.0 - 0.36 * max(0.0, y_norm)
            px = cx + math.cos(ang) * r * 0.82 * x_taper
            py = cy + y_norm * r * 0.88
            pts.append((px, py))
        return pts
    if shape == "pepper":
        pts = []
        steps = 30
        for i in range(steps):
            ang = (math.tau * i) / steps
            lobe = 1.0 + 0.14 * math.cos(3 * ang)
            px = cx + math.cos(ang) * r * 0.92 * lobe
            py = cy + math.sin(ang) * r * 0.82 * lobe
            pts.append((px, py))
        return pts
    if shape == "apple":
        pts = []
        steps = 30
        for i in range(steps):
            ang = (math.tau * i) / steps
            top_notch = -0.16 * math.exp(-((ang + math.pi / 2) ** 2) / 0.18)
            bot_notch = 0.12 * math.exp(-((ang - math.pi / 2) ** 2) / 0.18)
            rad_mod = 1.0 + top_notch + bot_notch
            px = cx + math.cos(ang) * r * 0.90 * rad_mod
            py = cy + math.sin(ang) * r * 0.88 * rad_mod
            pts.append((px, py))
        return pts
    return None


def build_base_item_sprite(spec: dict) -> pygame.Surface:
    radius = spec["radius"]
    pad = 24
    size = (radius + pad) * 2
    local = pygame.Surface((size, size), pygame.SRCALPHA)
    cx, cy = size // 2, size // 2

    shape = spec["shape"]
    outer = spec["outer"]
    stripe = spec["stripe"]
    rind = spec["rind"]
    seed = spec["seed"]

    if shape == "bomb":
        pygame.draw.circle(local, (*ACCENT_RED, 55), (cx, cy), radius + 9)
        for i in range(12):
            t = i / 11.0
            rr = max(3, int(radius * (1.0 - 0.62 * t)))
            ox = int(cx - radius * 0.25 * t)
            oy = int(cy - radius * 0.25 * t)
            pygame.draw.circle(local, shade_color(outer, 0.72 + 0.58 * t), (ox, oy), rr)
        pygame.draw.circle(local, (255, 70, 85), (cx, cy), radius, width=3)

        cap_rect = pygame.Rect(cx - 9, cy - radius - 10, 18, 12)
        pygame.draw.rect(local, (124, 130, 148), cap_rect, border_radius=3)
        pygame.draw.arc(
            local,
            (225, 195, 130),
            (cx - 4, cy - radius - 26, 22, 20),
            0.2,
            math.pi * 0.9,
            4,
        )
        spark_x, spark_y = cx + 15, cy - radius - 20
        pygame.draw.circle(local, ACCENT_GOLD, (spark_x, spark_y), 7)
        pygame.draw.circle(local, (255, 255, 255), (spark_x, spark_y), 3)

        x_off = int(radius * 0.28)
        pygame.draw.line(local, ACCENT_RED, (cx - x_off, cy - x_off), (cx + x_off, cy + x_off), 5)
        pygame.draw.line(local, ACCENT_RED, (cx + x_off, cy - x_off), (cx - x_off, cy + x_off), 5)
        pygame.draw.circle(local, (255, 255, 255, 110), (int(cx - radius * 0.34), int(cy - radius * 0.36)), 7)
        return local

    poly = _silhouette_points(shape, cx, cy, radius)
    if poly is not None:
        pygame.draw.polygon(local, (*outer, 55), _silhouette_points(shape, cx, cy, radius * 1.08))
        pygame.draw.polygon(local, outer, poly)
        inner_poly = _silhouette_points(shape, cx - radius * 0.12, cy - radius * 0.12, radius * 0.76)
        if inner_poly:
            pygame.draw.polygon(local, shade_color(outer, 1.18), inner_poly)
        pygame.draw.polygon(local, shade_color(outer, 0.52), poly, width=3)

        if shape == "carrot":
            for gy in (-0.42, -0.05, 0.32):
                y_line = cy + gy * radius
                half_w = radius * (0.42 - 0.18 * (gy + 0.5))
                pygame.draw.line(
                    local,
                    (*stripe, 155),
                    (int(cx - half_w * 0.7), int(y_line)),
                    (int(cx + half_w * 0.7), int(y_line)),
                    3,
                )
            for ang_off in (-0.45, 0.0, 0.45):
                top_y = cy - radius * 0.78
                tip_x = cx + math.sin(ang_off) * 20
                tip_y = top_y - 20
                pygame.draw.line(local, (42, 195, 76), (int(cx), int(top_y)), (int(tip_x), int(tip_y)), 5)
                pygame.draw.circle(local, (96, 232, 118), (int(tip_x), int(tip_y)), 5)

        elif shape == "strawberry":
            for row in range(-2, 3):
                for col_i in range(-2, 3):
                    sx = cx + col_i * (radius * 0.22)
                    sy = cy + row * (radius * 0.24)
                    pygame.draw.circle(local, seed, (int(sx), int(sy)), 2)
            cap_y = cy - radius * 0.76
            for lx_off in (-14, -5, 5, 14):
                pygame.draw.polygon(
                    local,
                    (36, 182, 68),
                    [(cx, cap_y + 4), (cx + lx_off, cap_y - 8), (cx + lx_off * 0.5, cap_y - 2)],
                )

        elif shape == "pepper":
            for lx in (-0.34, 0.34):
                pygame.draw.line(
                    local,
                    (*stripe, 135),
                    (int(cx + lx * radius), int(cy - radius * 0.65)),
                    (int(cx + lx * radius), int(cy + radius * 0.65)),
                    3,
                )
            pygame.draw.rect(local, (46, 176, 62), (cx - 5, cy - radius * 0.96, 10, 14), border_radius=3)

        elif shape == "apple":
            pygame.draw.line(
                local,
                (92, 54, 28),
                (int(cx), int(cy - radius * 0.78)),
                (int(cx + 6), int(cy - radius * 1.06)),
                4,
            )
            pygame.draw.ellipse(local, (58, 202, 78), (cx + 4, cy - radius * 1.04, 18, 10))
            pygame.draw.circle(local, seed, (int(cx - radius * 0.2), int(cy + radius * 0.05)), 3)

    else:
        pygame.draw.circle(local, (*outer, 60), (cx, cy), radius + 8)
        for i in range(14):
            t = i / 13.0
            r_step = max(2, int(radius * (1.0 - 0.66 * t)))
            ox = int(cx - radius * 0.28 * t)
            oy = int(cy - radius * 0.28 * t)
            pygame.draw.circle(local, shade_color(outer, 0.70 + 0.48 * t), (ox, oy), r_step)

        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.circle(mask, (255, 255, 255, 255), (cx, cy), radius)
        detail = pygame.Surface((size, size), pygame.SRCALPHA)

        if shape == "watermelon":
            for s in range(-2, 3):
                dx = s * (radius * 0.34)
                pygame.draw.ellipse(
                    detail,
                    (*stripe, 180),
                    (cx + dx - radius * 0.14, cy - radius * 0.92, radius * 0.28, radius * 1.84),
                )
        elif shape == "orange":
            for i in range(22):
                a = i * 2.39996
                dist = math.sqrt(i / 22.0) * (radius * 0.78)
                pygame.draw.circle(detail, (*stripe, 115), (int(cx + math.cos(a) * dist), int(cy + math.sin(a) * dist)), 2)
        elif shape == "dragonfruit":
            for k in range(6):
                a = k * (math.tau / 6)
                pygame.draw.circle(detail, (*rind, 180), (int(cx + math.cos(a) * radius * 0.62), int(cy + math.sin(a) * radius * 0.62)), 5)

        detail.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        local.blit(detail, (0, 0))
        pygame.draw.circle(local, shade_color(outer, 0.52), (cx, cy), radius, width=3)

        if shape == "tomato":
            top_y = cy - radius * 0.86
            for k in range(5):
                ang = k * (math.tau / 5) - math.pi / 2
                pygame.draw.line(
                    local,
                    (42, 186, 72),
                    (int(cx), int(top_y)),
                    (int(cx + math.cos(ang) * 14), int(top_y + math.sin(ang) * 14)),
                    4,
                )

    pygame.draw.circle(local, (255, 255, 255, 125), (int(cx - radius * 0.32), int(cy - radius * 0.34)), max(4, int(radius * 0.17)))
    return local


def build_base_half_sprite(spec: dict) -> pygame.Surface:
    r = spec["radius"]
    size = r * 2 + 18
    half_surf = pygame.Surface((size, size), pygame.SRCALPHA)
    cx, cy = size // 2, size // 2

    steps = 26
    outer_pts = [(cx, cy)]
    for i in range(steps + 1):
        ang = -math.pi / 2 + (math.pi * i) / steps
        outer_pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    pygame.draw.polygon(half_surf, (*spec["outer"], 255), outer_pts)

    rind_r = max(4, int(r * 0.86))
    rind_pts = [(cx, cy)]
    for i in range(steps + 1):
        ang = -math.pi / 2 + (math.pi * i) / steps
        rind_pts.append((cx + math.cos(ang) * rind_r, cy + math.sin(ang) * rind_r))
    pygame.draw.polygon(half_surf, (*spec["rind"], 255), rind_pts)

    inner_r = max(2, int(r * 0.75))
    inner_pts = [(cx, cy)]
    for i in range(steps + 1):
        ang = -math.pi / 2 + (math.pi * i) / steps
        inner_pts.append((cx + math.cos(ang) * inner_r, cy + math.sin(ang) * inner_r))
    pygame.draw.polygon(half_surf, (*spec["flesh"], 255), inner_pts)

    for s_i in range(5):
        ang = -math.pi * 0.38 + (math.pi * 0.76 * s_i) / 4
        sd = inner_r * 0.56
        sx = cx + math.cos(ang) * sd
        sy = cy + math.sin(ang) * sd
        pygame.draw.circle(half_surf, (*spec["seed"], 240), (int(sx), int(sy)), 3)

    pygame.draw.line(half_surf, (255, 255, 255, 210), (cx, cy - r), (cx, cy + r), 3)
    return half_surf


def build_rotation_table(base_surf: pygame.Surface, steps: int = ROTATION_STEPS) -> list:
    return [
        pygame.transform.rotozoom(base_surf, -(360.0 * i) / steps, 1.0)
        for i in range(steps)
    ]


def pick_rotated_frame(frames: list, angle_rad: float) -> pygame.Surface:
    steps = len(frames)
    idx = int((angle_rad % math.tau) / math.tau * steps) % steps
    return frames[idx]


# ==============================================================================
# GAME ENTITIES: FALLING ITEMS, HALVES, PARTICLES, SPLASHES, BOOM, POPUPS
# ==============================================================================
class FallingItem:
    def __init__(self, spec: dict, rot_table: dict, screen_w: int, screen_h: int):
        self.spec = spec
        self.frames = rot_table[spec["name"]]
        self.name = spec["name"]
        self.kind = spec["kind"]
        self.radius = spec["radius"]
        self.points = spec["points"]

        margin = max(130, int(screen_w * 0.14))
        right_safe = max(margin + 70, screen_w - PREVIEW_WIDTH - PREVIEW_MARGIN * 2 - 50)
        self.x = float(random.randint(margin, right_safe))
        self.y = float(-self.radius - random.randint(15, 95))

        self.vx = float(random.uniform(-90.0, 90.0))
        self.vy = float(random.uniform(135.0, 245.0))
        self.gravity = float(random.uniform(500.0, 650.0))

        self.angle = float(random.uniform(0, math.tau))
        self.ang_vel = float(random.uniform(-2.8, 2.8))
        self.sliced = False
        self.active = True

    def step(self, dt: float, screen_h: int):
        self.vy += self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.angle += self.ang_vel * dt

        if self.y - self.radius > screen_h + 90:
            self.active = False

    def draw(self, surface: pygame.Surface):
        img = pick_rotated_frame(self.frames, self.angle)
        surface.blit(img, img.get_rect(center=(int(self.x), int(self.y))))


class SlicedHalf:
    def __init__(self, item: FallingItem, half_rot_table: dict, side: int, cut_angle: float):
        self.spec = item.spec
        self.frames = half_rot_table[item.name]
        self.radius = item.radius
        self.side = side
        self.cut_angle = cut_angle

        nx = -math.sin(cut_angle) * side
        ny = math.cos(cut_angle) * side
        tx = math.cos(cut_angle) * side
        ty = math.sin(cut_angle) * side

        self.x = item.x + nx * 10.0
        self.y = item.y + ny * 10.0
        self.vx = item.vx * 0.6 + nx * random.uniform(140.0, 235.0) + tx * 45.0
        self.vy = item.vy * 0.5 + ny * random.uniform(120.0, 200.0) - 95.0
        self.gravity = 760.0
        self.rot = cut_angle + (0.0 if side > 0 else math.pi)
        self.rot_vel = side * random.uniform(3.4, 6.2)
        self.life = 1.4
        self.max_life = 1.4
        self.active = True

    def step(self, dt: float, screen_h: int):
        self.life -= dt
        if self.life <= 0:
            self.active = False
            return
        self.vy += self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.rot += self.rot_vel * dt
        if self.y - self.radius > screen_h + 110:
            self.active = False

    def draw(self, surface: pygame.Surface):
        img = pick_rotated_frame(self.frames, self.rot)
        alpha = max(0, min(255, int(255 * (self.life / self.max_life))))
        if alpha < 250:
            img = img.copy()
            img.set_alpha(alpha)
        surface.blit(img, img.get_rect(center=(int(self.x), int(self.y))))


class JuiceParticle:
    def __init__(self, x: float, y: float, color: tuple, speed_scale: float = 1.0):
        ang = random.uniform(0, math.tau)
        spd = random.uniform(95.0, 430.0) * speed_scale
        self.x = x
        self.y = y
        self.vx = math.cos(ang) * spd
        self.vy = math.sin(ang) * spd - random.uniform(45.0, 130.0)
        self.gravity = 640.0
        self.radius = random.uniform(3.5, 9.5)
        self.color = color
        self.life = random.uniform(0.35, 0.78)
        self.max_life = self.life
        self.active = True

    def step(self, dt: float):
        self.life -= dt
        if self.life <= 0:
            self.active = False
            return
        self.vy += self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.radius = max(1.0, self.radius * (1.0 - 0.65 * dt))

    def draw(self, surface: pygame.Surface):
        alpha = max(0, min(255, int(255 * (self.life / self.max_life))))
        r = max(1, int(self.radius))
        s = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(s, (*self.color, alpha), (r + 2, r + 2), r)
        surface.blit(s, (int(self.x - r - 2), int(self.y - r - 2)))


class JuiceSplash:
    def __init__(self, x: float, y: float, color: tuple):
        self.x = x
        self.y = y
        self.color = color
        self.life = 1.65
        self.max_life = 1.65
        self.blobs = []
        for _ in range(9):
            ang = random.uniform(0, math.tau)
            dist = random.uniform(0, 52)
            rad = random.uniform(12, 31)
            self.blobs.append((math.cos(ang) * dist, math.sin(ang) * dist, rad))

    def step(self, dt: float):
        self.life -= dt

    @property
    def active(self) -> bool:
        return self.life > 0

    def draw(self, surface: pygame.Surface):
        fade = max(0.0, self.life / self.max_life)
        alpha = int(92 * fade)
        if alpha <= 0:
            return
        max_r = 84
        splat = pygame.Surface((max_r * 2, max_r * 2), pygame.SRCALPHA)
        cx, cy = max_r, max_r
        for dx, dy, rad in self.blobs:
            pygame.draw.circle(splat, (*self.color, alpha), (int(cx + dx), int(cy + dy)), int(rad))
        surface.blit(splat, (int(self.x - cx), int(self.y - cy)))


class BombExplosion:
    """Reddish shockwave rings, fiery crimson core flash, and embers when slicing a bomb."""

    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y
        self.life = 0.65
        self.max_life = 0.65
        self.rings = [
            {"delay": 0.0, "max_r": 165.0, "width": 8, "color": (255, 52, 68)},
            {"delay": 0.07, "max_r": 230.0, "width": 5, "color": (255, 24, 48)},
            {"delay": 0.14, "max_r": 120.0, "width": 4, "color": (255, 110, 95)},
        ]
        self.embers = []
        for _ in range(28):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(140.0, 520.0)
            self.embers.append({
                "x": x,
                "y": y,
                "vx": math.cos(ang) * spd,
                "vy": math.sin(ang) * spd - 60.0,
                "r": random.uniform(3.0, 7.5),
                "color": random.choice([
                    (255, 45, 65),
                    (220, 20, 45),
                    (255, 95, 85),
                    (175, 15, 35),
                ]),
            })

    @property
    def active(self) -> bool:
        return self.life > 0

    def step(self, dt: float):
        self.life = max(0.0, self.life - dt)
        for em in self.embers:
            em["vy"] += 520.0 * dt
            em["x"] += em["vx"] * dt
            em["y"] += em["vy"] * dt
            em["r"] = max(1.0, em["r"] * (1.0 - 1.2 * dt))

    def draw(self, surface: pygame.Surface):
        elapsed = self.max_life - self.life
        fade = max(0.0, self.life / self.max_life)
        w, h = surface.get_size()

        layer = pygame.Surface((w, h), pygame.SRCALPHA)

        if elapsed < 0.24:
            flash_t = 1.0 - (elapsed / 0.24)
            core_r = int(18 + 95 * (1.0 - flash_t * 0.4))
            pygame.draw.circle(layer, (255, 45, 65, int(135 * flash_t)), (int(self.x), int(self.y)), core_r)
            pygame.draw.circle(
                layer,
                (255, 120, 110, int(170 * flash_t)),
                (int(self.x), int(self.y)),
                int(core_r * 0.55),
            )

        for ring in self.rings:
            r_elapsed = elapsed - ring["delay"]
            if r_elapsed > 0:
                span = max(0.15, self.max_life - ring["delay"])
                prog = min(1.0, r_elapsed / span)
                ease_out = 1.0 - ((1.0 - prog) ** 2)
                cur_r = max(4, int(ring["max_r"] * ease_out))
                alpha = int(225 * (1.0 - prog))
                if alpha > 0:
                    pygame.draw.circle(
                        layer,
                        (*ring["color"], alpha),
                        (int(self.x), int(self.y)),
                        cur_r,
                        width=max(2, int(ring["width"] * (1.0 - 0.5 * prog))),
                    )

        for em in self.embers:
            alpha = int(240 * fade)
            if alpha > 0:
                pygame.draw.circle(
                    layer,
                    (*em["color"], alpha),
                    (int(em["x"]), int(em["y"])),
                    max(1, int(em["r"])),
                )

        surface.blit(layer, (0, 0))


class FloatingCallout:
    def __init__(self, text: str, x: float, y: float, color: tuple, font):
        self.text = text
        self.x = x
        self.y = y
        self.vy = -72.0
        self.color = color
        self.font = font
        self.life = 1.15
        self.max_life = 1.15
        self.active = True

    def step(self, dt: float):
        self.life -= dt
        if self.life <= 0:
            self.active = False
            return
        self.y += self.vy * dt
        self.vy *= 0.94

    def draw(self, surface: pygame.Surface):
        alpha = max(0, min(255, int(255 * (self.life / self.max_life))))
        lbl = self.font.render(self.text, True, self.color)
        temp = pygame.Surface(lbl.get_size(), pygame.SRCALPHA)
        temp.blit(lbl, (0, 0))
        temp.set_alpha(alpha)
        surface.blit(temp, temp.get_rect(center=(int(self.x), int(self.y))))


class ConfettiPiece:
    """Continuous celebratory particle for the 1000-score milestone until restart."""
    PALETTE = [ACCENT_GOLD, ACCENT_NEON, ACCENT_PINK, (130, 170, 255), TEXT_WHITE]

    def __init__(self, screen_w: int, screen_h: int, random_y: bool = False):
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.x = random.uniform(20, max(40, screen_w - 20))
        self.y = random.uniform(-screen_h, -10) if not random_y else random.uniform(-40, screen_h * 0.85)
        self.vx = random.uniform(-65.0, 65.0)
        self.vy = random.uniform(95.0, 230.0)
        self.w = random.uniform(7.0, 14.0)
        self.h = random.uniform(4.0, 8.0)
        self.angle = random.uniform(0, math.tau)
        self.spin = random.uniform(-6.0, 6.0)
        self.sway_phase = random.uniform(0, math.tau)
        self.color = random.choice(self.PALETTE)

    def step(self, dt: float, elapsed: float):
        self.sway_phase += dt * 4.2
        self.x += (self.vx + math.cos(self.sway_phase) * 42.0) * dt
        self.y += self.vy * dt
        self.angle += self.spin * dt
        if self.y > self.screen_h + 24:
            self.x = random.uniform(20, max(40, self.screen_w - 20))
            self.y = random.uniform(-45, -10)
            self.vy = random.uniform(95.0, 230.0)

    def draw(self, surface: pygame.Surface):
        surf = pygame.Surface((int(self.w) + 6, int(self.h) + 6), pygame.SRCALPHA)
        pygame.draw.rect(surf, (*self.color, 225), (3, 3, int(self.w), int(self.h)), border_radius=2)
        rot = pygame.transform.rotate(surf, -math.degrees(self.angle))
        surface.blit(rot, rot.get_rect(center=(int(self.x), int(self.y))))


# ==============================================================================
# COLLISION, NEON TRAIL & LITTLE SWORD/KNIFE RENDERER
# ==============================================================================
def segment_circle_intersect(p1: tuple, p2: tuple, center: tuple, radius: float) -> bool:
    x1, y1 = p1
    x2, y2 = p2
    cx, cy = center
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq == 0:
        return math.hypot(cx - x1, cy - y1) <= radius
    t = max(0.0, min(1.0, ((cx - x1) * dx + (cy - y1) * dy) / len_sq))
    closest_x = x1 + t * dx
    closest_y = y1 + t * dy
    return math.hypot(cx - closest_x, cy - closest_y) <= radius


def draw_little_sword(surface: pygame.Surface, pos: tuple, angle: float, speed_boost: float = 0.0):
    x, y = pos
    blade_len = 38 + speed_boost * 6.0
    blade_half_w = 5.5
    guard_half_w = 11.0
    grip_len = 13.0

    size = 116
    sw = pygame.Surface((size, size), pygame.SRCALPHA)
    cx, cy = size // 2, size // 2

    pygame.draw.circle(sw, (0, 245, 212, 62), (cx + 18, cy), 24)

    blade_pts = [
        (cx - 4, cy - blade_half_w),
        (cx + blade_len - 10, cy - blade_half_w * 0.72),
        (cx + blade_len + 6, cy),
        (cx + blade_len - 10, cy + blade_half_w * 0.72),
        (cx - 4, cy + blade_half_w),
    ]
    pygame.draw.polygon(sw, (225, 236, 248, 255), blade_pts)
    pygame.draw.line(sw, (0, 245, 212, 255), (cx - 2, cy - blade_half_w + 1), (cx + blade_len + 5, cy), 2)
    pygame.draw.line(sw, (140, 162, 188, 220), (cx - 2, cy), (cx + blade_len - 6, cy), 1)

    guard_rect = pygame.Rect(cx - 8, cy - guard_half_w, 5, guard_half_w * 2)
    pygame.draw.rect(sw, (*ACCENT_GOLD, 255), guard_rect, border_radius=2)

    grip_rect = pygame.Rect(cx - 8 - grip_len, cy - 3, grip_len, 6)
    pygame.draw.rect(sw, (72, 42, 96, 255), grip_rect, border_radius=2)
    pygame.draw.circle(sw, (*ACCENT_PINK, 255), (cx - 8 - grip_len - 2, cy), 4)

    rotated = pygame.transform.rotate(sw, -math.degrees(angle))
    surface.blit(rotated, rotated.get_rect(center=(int(x), int(y))))


def draw_neon_trail(surface: pygame.Surface, trail_points: list, now: float, sword_angle: float, speed_boost: float):
    active = [(x, y, t) for (x, y, t) in trail_points if now - t <= TRAIL_MAX_AGE]
    if len(active) >= 2:
        glow_layer = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        for i in range(1, len(active)):
            x1, y1, t1 = active[i - 1]
            x2, y2, t2 = active[i]
            age_ratio = max(0.0, 1.0 - ((now - t2) / TRAIL_MAX_AGE))
            prog = i / (len(active) - 1)
            strength = age_ratio * prog

            outer_w = max(4, int(28 * strength))
            mid_w = max(2, int(14 * strength))
            core_w = max(2, int(5 * strength))

            outer_a = min(220, int(98 * strength))
            mid_a = min(245, int(180 * strength))
            core_a = min(255, int(250 * strength))

            pygame.draw.line(glow_layer, (0, 245, 212, outer_a), (x1, y1), (x2, y2), outer_w)
            pygame.draw.line(glow_layer, (110, 255, 235, mid_a), (x1, y1), (x2, y2), mid_w)
            pygame.draw.line(glow_layer, (255, 255, 255, core_a), (x1, y1), (x2, y2), core_w)

        surface.blit(glow_layer, (0, 0))

    if active:
        tx, ty, t_last = active[-1]
        if now - t_last <= TRAIL_MAX_AGE:
            draw_little_sword(surface, (tx, ty), sword_angle, speed_boost)


# ==============================================================================
# ARCADE UI, MENU, 1000-SCORE CELEBRATION & BACKGROUND RENDERING
# ==============================================================================
def build_gradient_background(width: int, height: int) -> pygame.Surface:
    bg = pygame.Surface((width, height))
    y_idx = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    top = np.array(BG_TOP, dtype=np.float32)
    bot = np.array(BG_BOTTOM, dtype=np.float32)
    grad = (top * (1.0 - y_idx) + bot * y_idx).astype(np.uint8)
    grad_wh = np.broadcast_to(grad[:, None, :], (height, width, 3)).transpose(1, 0, 2).copy()
    pygame.surfarray.blit_array(bg, grad_wh)

    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.circle(overlay, (255, 64, 129, 24), (width // 2, height // 2), int(min(width, height) * 0.45))
    for gx in range(0, width, 90):
        pygame.draw.line(overlay, (255, 255, 255, 10), (gx, 0), (gx, height), 1)
    for gy in range(0, height, 90):
        pygame.draw.line(overlay, (255, 255, 255, 10), (0, gy), (width, gy), 1)
    bg.blit(overlay, (0, 0))
    return bg


def draw_camera_preview(
    surface: pygame.Surface,
    frame_bgr,
    tip_norm,
    camera_ready: bool,
    backend: str,
    font_small,
):
    w, _ = surface.get_size()
    prev_h = int(PREVIEW_WIDTH * 0.75)
    box_x = w - PREVIEW_WIDTH - PREVIEW_MARGIN
    box_y = PREVIEW_MARGIN
    rect = pygame.Rect(box_x, box_y, PREVIEW_WIDTH, prev_h)

    panel = pygame.Surface((PREVIEW_WIDTH + 8, prev_h + 8), pygame.SRCALPHA)
    pygame.draw.rect(panel, (12, 14, 26, 195), (0, 0, PREVIEW_WIDTH + 8, prev_h + 8), border_radius=12)
    pygame.draw.rect(panel, (*ACCENT_NEON, 140), (0, 0, PREVIEW_WIDTH + 8, prev_h + 8), width=2, border_radius=12)
    surface.blit(panel, (box_x - 4, box_y - 4))

    if camera_ready and frame_bgr is not None and frame_bgr.size > 0:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (PREVIEW_WIDTH, prev_h), interpolation=cv2.INTER_LINEAR)
        cam_surf = pygame.surfarray.make_surface(np.transpose(resized, (1, 0, 2)))
        surface.blit(cam_surf, rect.topleft)

        if tip_norm is not None:
            tx = int(box_x + tip_norm[0] * PREVIEW_WIDTH)
            ty = int(box_y + tip_norm[1] * prev_h)
            pygame.draw.circle(surface, ACCENT_NEON, (tx, ty), 7)
            pygame.draw.circle(surface, TEXT_WHITE, (tx, ty), 3)
        status_txt = f"CAM ({backend})"
    else:
        pygame.draw.rect(surface, (24, 20, 38), rect, border_radius=8)
        msg = font_small.render("Mouse Blade Mode", True, TEXT_MUTED)
        surface.blit(msg, msg.get_rect(center=rect.center))
        status_txt = "MOUSE FALLBACK"

    tag = font_small.render(status_txt, True, ACCENT_NEON if camera_ready else ACCENT_GOLD)
    surface.blit(tag, (box_x + 8, box_y + prev_h - 22))


def draw_hud(
    surface: pygame.Surface,
    score: int,
    best_score: int,
    time_left: float,
    combo_count: int,
    reached_1000: bool,
    fonts: dict,
):
    w, _ = surface.get_size()

    score_card = pygame.Surface((230, 82), pygame.SRCALPHA)
    pygame.draw.rect(score_card, (15, 18, 34, 190), (0, 0, 230, 82), border_radius=14)
    border_col = ACCENT_GOLD if reached_1000 else ACCENT_NEON
    pygame.draw.rect(score_card, (*border_col, 175), (0, 0, 230, 82), width=2, border_radius=14)
    surface.blit(score_card, (22, 18))

    lbl_score = fonts["small"].render("SCORE", True, TEXT_MUTED)
    val_score = fonts["large"].render(f"{score}", True, ACCENT_GOLD if reached_1000 else TEXT_WHITE)
    surface.blit(lbl_score, (36, 23))
    surface.blit(val_score, (36, 41))

    best_card = pygame.Surface((190, 64), pygame.SRCALPHA)
    pygame.draw.rect(best_card, (24, 18, 40, 190), (0, 0, 190, 64), border_radius=14)
    pygame.draw.rect(best_card, (*ACCENT_GOLD, 165), (0, 0, 190, 64), width=2, border_radius=14)
    surface.blit(best_card, (264, 18))

    lbl_best = fonts["small"].render("BEST SCORE", True, ACCENT_GOLD)
    val_best = fonts["med"].render(f"{best_score}", True, TEXT_WHITE)
    surface.blit(lbl_best, (278, 22))
    surface.blit(val_best, (278, 40))

    time_clamped = max(0.0, time_left)
    timer_col = ACCENT_RED if time_clamped <= 10.0 else ACCENT_NEON
    timer_card = pygame.Surface((155, 64), pygame.SRCALPHA)
    pygame.draw.rect(timer_card, (15, 18, 34, 190), (0, 0, 155, 64), border_radius=14)
    pygame.draw.rect(timer_card, (*timer_col, 165), (0, 0, 155, 64), width=2, border_radius=14)
    surface.blit(timer_card, (466, 18))

    lbl_time = fonts["small"].render("TIME", True, TEXT_MUTED)
    val_time = fonts["med"].render(f"{time_clamped:04.1f}s", True, timer_col)
    surface.blit(lbl_time, (480, 22))
    surface.blit(val_time, (480, 40))

    if combo_count >= 2:
        combo_txt = fonts["med"].render(f"{combo_count}x COMBO!", True, ACCENT_PINK)
        surface.blit(combo_txt, (24, 112))

    if reached_1000:
        badge_w = 270
        badge = pygame.Surface((badge_w, 42), pygame.SRCALPHA)
        pygame.draw.rect(badge, (65, 36, 10, 220), (0, 0, badge_w, 42), border_radius=12)
        pygame.draw.rect(badge, (*ACCENT_GOLD, 240), (0, 0, badge_w, 42), width=2, border_radius=12)
        b_text = fonts["small"].render("1000+ SCORE CELEBRATION ACTIVE", True, ACCENT_GOLD)
        badge.blit(b_text, b_text.get_rect(center=(badge_w // 2, 21)))
        surface.blit(badge, (w // 2 - badge_w // 2, 104))


def draw_start_menu(surface: pygame.Surface, best_score: int, now: float, fonts: dict):
    w, h = surface.get_size()
    dim = pygame.Surface((w, h), pygame.SRCALPHA)
    dim.fill((10, 7, 22, 145))
    surface.blit(dim, (0, 0))

    card_w = min(620, w - 70)
    card_h = min(430, h - 70)
    cx = (w - card_w) // 2
    cy = (h - card_h) // 2

    panel = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
    pygame.draw.rect(panel, (20, 14, 42, 235), (0, 0, card_w, card_h), border_radius=24)
    pygame.draw.rect(panel, (*ACCENT_NEON, 215), (0, 0, card_w, card_h), width=3, border_radius=24)

    title = fonts["large"].render("BLADE SLICER", True, ACCENT_NEON)
    subtitle = fonts["med"].render("Slice Fruits & Veggies • Dodge Red Bombs", True, TEXT_WHITE)
    best_line = fonts["med"].render(f"Best Score: {best_score}", True, ACCENT_GOLD)
    tip_line = fonts["small"].render(
        f"Reach {TARGET_SCORE_CELEBRATION}+ pts for celebration • Bombs cost {BOMB_PENALTY} pts",
        True,
        TEXT_MUTED,
    )

    pulse = 0.65 + 0.35 * math.sin(now * 5.0)
    prompt_col = (
        int(ACCENT_GOLD[0] * pulse + ACCENT_PINK[0] * (1.0 - pulse)),
        int(ACCENT_GOLD[1] * pulse + ACCENT_PINK[1] * (1.0 - pulse)),
        int(ACCENT_GOLD[2] * pulse + ACCENT_PINK[2] * (1.0 - pulse)),
    )
    prompt = fonts["med"].render("PRESS [SPACE] TO START", True, prompt_col)

    panel.blit(title, title.get_rect(center=(card_w // 2, 68)))
    panel.blit(subtitle, subtitle.get_rect(center=(card_w // 2, 128)))
    panel.blit(best_line, best_line.get_rect(center=(card_w // 2, 192)))
    panel.blit(tip_line, tip_line.get_rect(center=(card_w // 2, 242)))

    cta_w, cta_h = min(380, card_w - 60), 58
    cta_rect = pygame.Rect((card_w - cta_w) // 2, card_h - 115, cta_w, cta_h)
    pygame.draw.rect(panel, (34, 24, 66, 245), cta_rect, border_radius=14)
    pygame.draw.rect(panel, (*ACCENT_GOLD, 245), cta_rect, width=2, border_radius=14)
    panel.blit(prompt, prompt.get_rect(center=cta_rect.center))

    surface.blit(panel, (cx, cy))


def draw_congrats_overlay(
    surface: pygame.Surface,
    score: int,
    since_1000: float,
    confetti: list,
    fonts: dict,
):
    """Animated congratulations banner/pop-up active from 1000+ score until restart."""
    w, h = surface.get_size()

    for piece in confetti:
        piece.draw(surface)

    pop_t = min(1.0, since_1000 / 0.45)
    ease = 1.0 - ((1.0 - pop_t) ** 3)
    bob = math.sin(since_1000 * 4.5) * 7.0
    pulse = 0.5 + 0.5 * math.sin(since_1000 * 7.0)

    banner_w = min(640, w - 80)
    banner_h = 152
    bx = (w - banner_w) // 2
    by = int(h * 0.24 - (1.0 - ease) * 90 + bob)

    glow = pygame.Surface((banner_w + 28, banner_h + 28), pygame.SRCALPHA)
    pygame.draw.rect(
        glow,
        (*ACCENT_GOLD, int(45 + 40 * pulse)),
        (0, 0, banner_w + 28, banner_h + 28),
        border_radius=26,
    )
    surface.blit(glow, (bx - 14, by - 14))

    card = pygame.Surface((banner_w, banner_h), pygame.SRCALPHA)
    pygame.draw.rect(card, (22, 14, 44, 228), (0, 0, banner_w, banner_h), border_radius=20)
    pygame.draw.rect(card, (*ACCENT_GOLD, 245), (0, 0, banner_w, banner_h), width=3, border_radius=20)

    for sx_local in (44, banner_w - 44):
        sy_local = banner_h // 2
        star_pts = []
        rot_ang = since_1000 * 2.2
        for k in range(10):
            ang = rot_ang + k * (math.pi / 5)
            rad = 18 if k % 2 == 0 else 8
            star_pts.append((sx_local + math.cos(ang) * rad, sy_local + math.sin(ang) * rad))
        pygame.draw.polygon(card, ACCENT_GOLD, star_pts)

    title_surf = fonts["large"].render("CONGRATULATIONS!", True, ACCENT_GOLD)
    sub_surf = fonts["med"].render(f"You reached {score} points (1000+ Milestone)!", True, TEXT_WHITE)
    note_surf = fonts["small"].render("Celebration stays active until restart [SPACE]", True, ACCENT_NEON)

    card.blit(title_surf, title_surf.get_rect(center=(banner_w // 2, 46)))
    card.blit(sub_surf, sub_surf.get_rect(center=(banner_w // 2, 92)))
    card.blit(note_surf, note_surf.get_rect(center=(banner_w // 2, 126)))

    surface.blit(card, (bx, by))


def draw_game_over(
    surface: pygame.Surface,
    score: int,
    best_score: int,
    new_best: bool,
    reached_1000: bool,
    now: float,
    fonts: dict,
):
    w, h = surface.get_size()
    dim = pygame.Surface((w, h), pygame.SRCALPHA)
    dim.fill((8, 6, 18, 185))
    surface.blit(dim, (0, 0))

    card_w, card_h = min(560, w - 60), 340
    cx, cy = (w - card_w) // 2, (h - card_h) // 2

    panel = pygame.Surface((card_w, card_h), pygame.SRCALPHA)
    pygame.draw.rect(panel, (20, 16, 38, 240), (0, 0, card_w, card_h), border_radius=22)
    pygame.draw.rect(panel, (*ACCENT_GOLD, 220), (0, 0, card_w, card_h), width=3, border_radius=22)

    t1 = fonts["large"].render("ROUND COMPLETE!", True, ACCENT_PINK)
    t2 = fonts["med"].render(f"Your Score: {score}", True, TEXT_WHITE)
    best_label = f"Best Score: {best_score}  (NEW BEST!)" if new_best else f"Best Score: {best_score}"
    t3 = fonts["med"].render(best_label, True, ACCENT_GOLD)

    if reached_1000:
        status_msg = "1000+ Milestone Unlocked!"
        status_col = ACCENT_NEON
    else:
        status_msg = f"Goal: {TARGET_SCORE_CELEBRATION} pts for 1000+ celebration"
        status_col = TEXT_MUTED
    t4 = fonts["small"].render(status_msg, True, status_col)

    pulse = 0.7 + 0.3 * math.sin(now * 5.0)
    restart_col = (
        int(ACCENT_NEON[0] * pulse),
        int(ACCENT_NEON[1] * pulse),
        int(ACCENT_NEON[2] * pulse),
    )
    t5 = fonts["med"].render("Press [SPACE] to Restart", True, restart_col)

    panel.blit(t1, t1.get_rect(center=(card_w // 2, 52)))
    panel.blit(t2, t2.get_rect(center=(card_w // 2, 112)))
    panel.blit(t3, t3.get_rect(center=(card_w // 2, 158)))
    panel.blit(t4, t4.get_rect(center=(card_w // 2, 204)))
    panel.blit(t5, t5.get_rect(center=(card_w // 2, 276)))

    surface.blit(panel, (cx, cy))


# ==============================================================================
# MAIN GAME LOOP
# ==============================================================================
def run_game(camera_index: int = 0):
    pygame.init()
    pygame.display.set_caption("Blade Slicer")
    screen = pygame.display.set_mode((1280, 720), pygame.RESIZABLE)
    clock = pygame.time.Clock()

    fonts = {
        "small": pygame.font.SysFont("segoeui", 18, bold=True),
        "med": pygame.font.SysFont("segoeui", 28, bold=True),
        "large": pygame.font.SysFont("segoeui", 42, bold=True),
    }

    full_rot_table = {}
    half_rot_table = {}
    for spec in ITEM_SPECS + [BOMB_SPEC]:
        full_rot_table[spec["name"]] = build_rotation_table(build_base_item_sprite(spec))
        if spec["kind"] != "bomb":
            half_rot_table[spec["name"]] = build_rotation_table(build_base_half_sprite(spec))

    tracker = AsyncIndexFingerTracker(camera_index=camera_index)
    smoother = SmoothPointer()

    def rebuild_bg(w, h):
        return build_gradient_background(max(320, w), max(240, h))

    bg_surf = rebuild_bg(*screen.get_size())
    best_score = load_best_score()

    def create_state(mode: str):
        return {
            "mode": mode,
            "score": 0,
            "new_best": False,
            "time_left": ROUND_DURATION,
            "reached_1000": False,
            "celebration_elapsed": 0.0,
            "confetti": [],
            "items": [],
            "halves": [],
            "particles": [],
            "splashes": [],
            "explosions": [],
            "boom_flash": 0.0,
            "callouts": [],
            "trail": [],
            "last_pointer": None,
            "sword_angle": -0.5,
            "speed_boost": 0.0,
            "spawn_timer": 0.35,
            "combo_count": 0,
            "last_slice_t": -10.0,
        }

    state = create_state("menu")
    accumulator = 0.0
    prev_wall_t = time.perf_counter()
    running = True

    while running:
        now = time.perf_counter()
        frame_dt = min(0.05, max(0.0, now - prev_wall_t))
        prev_wall_t = now

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.VIDEORESIZE:
                screen = pygame.display.set_mode((event.w, event.h), pygame.RESIZABLE)
                bg_surf = rebuild_bg(event.w, event.h)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    if state["mode"] in ("menu", "game_over"):
                        smoother.reset()
                        state = create_state("playing")

        w, h = screen.get_size()
        cam_frame, tip_norm = tracker.get_latest()

        raw_pos = None
        if tip_norm is not None:
            raw_pos = (tip_norm[0] * w, tip_norm[1] * h)
        else:
            mouse_btns = pygame.mouse.get_pressed(num_buttons=3)
            if mouse_btns[0] or not tracker.camera_ready:
                mx, my = pygame.mouse.get_pos()
                if pygame.mouse.get_focused():
                    raw_pos = (float(mx), float(my))

        smooth_pos = smoother.update(raw_pos, now)
        if smooth_pos is not None:
            if state["last_pointer"] is not None:
                dx = smooth_pos[0] - state["last_pointer"][0]
                dy = smooth_pos[1] - state["last_pointer"][1]
                dist = math.hypot(dx, dy)
                if dist > 2.2:
                    target_ang = math.atan2(dy, dx)
                    angle_factor = min(0.65, 0.24 + (dist / 45.0) * 0.41)
                    state["sword_angle"] = lerp_angle(state["sword_angle"], target_ang, angle_factor)
                target_boost = min(1.5, dist / 26.0)
                state["speed_boost"] += (target_boost - state["speed_boost"]) * 0.25

                # Interpolate sub-points on fast strokes so the neon ribbon stays continuous
                steps = max(1, min(4, int(dist // 18)))
                for s in range(1, steps + 1):
                    frac = s / steps
                    ix = state["last_pointer"][0] + dx * frac
                    iy = state["last_pointer"][1] + dy * frac
                    it = now - frame_dt * (1.0 - frac)
                    state["trail"].append((ix, iy, it))
            else:
                state["trail"].append((smooth_pos[0], smooth_pos[1], now))

            if len(state["trail"]) > TRAIL_MAX_POINTS:
                state["trail"] = state["trail"][-TRAIL_MAX_POINTS:]
        else:
            state["speed_boost"] *= max(0.0, 1.0 - frame_dt * 10.0)
            state["last_pointer"] = None

        accumulator += frame_dt
        while accumulator >= FIXED_DT:
            accumulator -= FIXED_DT

            if state["mode"] == "playing":
                state["time_left"] -= FIXED_DT
                if state["time_left"] <= 0.0:
                    state["time_left"] = 0.0
                    state["mode"] = "game_over"
                    if state["score"] > best_score:
                        best_score = state["score"]
                        state["new_best"] = True
                        save_best_score(best_score)

                state["spawn_timer"] -= FIXED_DT
                if state["spawn_timer"] <= 0.0:
                    burst = random.randint(1, 3)
                    for _ in range(burst):
                        spec = BOMB_SPEC if random.random() < 0.16 else random.choice(ITEM_SPECS)
                        state["items"].append(FallingItem(spec, full_rot_table, w, h))
                    state["spawn_timer"] = random.uniform(0.65, 1.25)

                if smooth_pos is not None and state["last_pointer"] is not None:
                    p1 = state["last_pointer"]
                    p2 = smooth_pos
                    cut_ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0])

                    for item in state["items"]:
                        if not item.active or item.sliced:
                            continue
                        if segment_circle_intersect(p1, p2, (item.x, item.y), item.radius * 0.92):
                            item.sliced = True
                            item.active = False

                            if item.kind == "bomb":
                                state["score"] = max(0, state["score"] - BOMB_PENALTY)
                                state["combo_count"] = 0
                                state["boom_flash"] = 1.0
                                state["explosions"].append(BombExplosion(item.x, item.y))
                                state["callouts"].append(
                                    FloatingCallout(f"-{BOMB_PENALTY} BOOM!", item.x, item.y, (255, 75, 85), fonts["med"])
                                )
                                for _ in range(26):
                                    state["particles"].append(JuiceParticle(item.x, item.y, (255, 48, 66), 1.45))
                            else:
                                if now - state["last_slice_t"] <= COMBO_WINDOW:
                                    state["combo_count"] += 1
                                else:
                                    state["combo_count"] = 1
                                state["last_slice_t"] = now

                                bonus = 5 * (state["combo_count"] - 1) if state["combo_count"] >= 3 else 0
                                gained = item.points + bonus
                                state["score"] += gained

                                if state["score"] > best_score:
                                    best_score = state["score"]
                                    state["new_best"] = True

                                state["splashes"].append(JuiceSplash(item.x, item.y, item.spec["juice"]))
                                for _ in range(14):
                                    state["particles"].append(JuiceParticle(item.x, item.y, item.spec["juice"], 1.0))

                                if item.name in half_rot_table:
                                    state["halves"].append(SlicedHalf(item, half_rot_table, 1, cut_ang))
                                    state["halves"].append(SlicedHalf(item, half_rot_table, -1, cut_ang))

                                label = f"+{gained}" if bonus == 0 else f"+{gained} ({state['combo_count']}x!)"
                                col = ACCENT_GOLD if bonus > 0 else ACCENT_NEON
                                state["callouts"].append(FloatingCallout(label, item.x, item.y, col, fonts["med"]))

                if not state["reached_1000"] and state["score"] >= TARGET_SCORE_CELEBRATION:
                    state["reached_1000"] = True
                    state["celebration_elapsed"] = 0.0
                    state["confetti"] = [ConfettiPiece(w, h, random_y=True) for _ in range(75)]
                    state["callouts"].append(
                        FloatingCallout("1000 SCORE!", w * 0.5, h * 0.42, ACCENT_GOLD, fonts["large"])
                    )

            state["last_pointer"] = smooth_pos

            if state["mode"] in ("playing", "game_over"):
                for item in state["items"]:
                    item.step(FIXED_DT, h)
                state["items"] = [it for it in state["items"] if it.active]

                for half in state["halves"]:
                    half.step(FIXED_DT, h)
                state["halves"] = [hf for hf in state["halves"] if hf.active]

                for pt in state["particles"]:
                    pt.step(FIXED_DT)
                state["particles"] = [pt for pt in state["particles"] if pt.active]

                for sp in state["splashes"]:
                    sp.step(FIXED_DT)
                state["splashes"] = [sp for sp in state["splashes"] if sp.active]

                for ex in state["explosions"]:
                    ex.step(FIXED_DT)
                state["explosions"] = [ex for ex in state["explosions"] if ex.active]
                state["boom_flash"] = max(0.0, state["boom_flash"] - FIXED_DT * 2.8)

                for co in state["callouts"]:
                    co.step(FIXED_DT)
                state["callouts"] = [co for co in state["callouts"] if co.active]

                if state["reached_1000"]:
                    state["celebration_elapsed"] += FIXED_DT
                    for piece in state["confetti"]:
                        piece.step(FIXED_DT, state["celebration_elapsed"])

        frame_canvas = pygame.Surface((w, h))
        frame_canvas.blit(bg_surf, (0, 0))

        if state["mode"] in ("playing", "game_over"):
            for sp in state["splashes"]:
                sp.draw(frame_canvas)
            for half in state["halves"]:
                half.draw(frame_canvas)
            for item in state["items"]:
                item.draw(frame_canvas)
            for pt in state["particles"]:
                pt.draw(frame_canvas)
            for ex in state["explosions"]:
                ex.draw(frame_canvas)

            if state["boom_flash"] > 0.0:
                red_tint = pygame.Surface((w, h), pygame.SRCALPHA)
                red_tint.fill((220, 24, 42, int(68 * state["boom_flash"])))
                frame_canvas.blit(red_tint, (0, 0))

            if state["reached_1000"]:
                draw_congrats_overlay(
                    frame_canvas,
                    state["score"],
                    state["celebration_elapsed"],
                    state["confetti"],
                    fonts,
                )

            draw_hud(
                frame_canvas,
                state["score"],
                best_score,
                state["time_left"],
                state["combo_count"],
                state["reached_1000"],
                fonts,
            )

        draw_neon_trail(frame_canvas, state["trail"], now, state["sword_angle"], state["speed_boost"])

        for co in state["callouts"]:
            co.draw(frame_canvas)

        draw_camera_preview(frame_canvas, cam_frame, tip_norm, tracker.camera_ready, tracker.backend, fonts["small"])

        if state["mode"] == "menu":
            draw_start_menu(frame_canvas, best_score, now, fonts)
        elif state["mode"] == "game_over":
            draw_game_over(
                frame_canvas,
                state["score"],
                best_score,
                state["new_best"],
                state["reached_1000"],
                now,
                fonts,
            )

        shake_x = 0
        shake_y = 0
        if state["boom_flash"] > 0.0:
            mag = 10.0 * state["boom_flash"]
            shake_x = int(random.uniform(-mag, mag))
            shake_y = int(random.uniform(-mag, mag))

        screen.fill(BG_TOP)
        screen.blit(frame_canvas, (shake_x, shake_y))

        pygame.display.flip()
        clock.tick(FPS)

    save_best_score(best_score)
    tracker.close()
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    run_game()
