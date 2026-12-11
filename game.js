const canvas = document.getElementById("gameCanvas");
const ctx = canvas.getContext("2d");

const scoreEl = document.getElementById("score");
const bestScoreEl = document.getElementById("bestScore");
const timeLeftEl = document.getElementById("timeLeft");
const shakeBtn = document.getElementById("shakeBtn");
const webcamBtn = document.getElementById("webcamBtn");
const restartBtn = document.getElementById("restartBtn");
const playBtn = document.getElementById("playBtn");
const playAgainBtn = document.getElementById("playAgainBtn");
const startOverlay = document.getElementById("startOverlay");
const gameOverOverlay = document.getElementById("gameOverOverlay");
const gameOverTitleEl = document.getElementById("gameOverTitle");
const finalScoreEl = document.getElementById("finalScore");
const videoEl = document.getElementById("webcamVideo");

const CFG = window.FRUITS_CONFIG;
const BEST_SCORE_KEY = "finger_fruit_ninja_best";
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// Preload SVG assets so fruits never flicker on first spawn
const fruitImages = {};
for (const f of CFG.FRUITS) {
  const img = new Image();
  img.src = f.svg;
  fruitImages[f.id] = img;
}

let score = 0;
let bestScore = Number(localStorage.getItem(BEST_SCORE_KEY) || 0);
let timeLeft = CFG.ROUND_DURATION;
let started = false;
let gameOver = false;
let shakeEnabled = !reducedMotion;
let shakeTime = 0;
let lastTime = performance.now();
let spawnTimer = 0;
let swipeCombo = 0;
let knifePos = { x: -200, y: -200, angle: -0.6, active: false };
let glintPhase = 0;

const items = [];
const halves = [];
const particles = [];
const popups = [];
const trail = [];
let pointerDown = false;

bestScoreEl.textContent = bestScore;
shakeBtn.textContent = shakeEnabled ? "Shake: ON" : "Shake: OFF";

shakeBtn.addEventListener("click", () => {
  shakeEnabled = !shakeEnabled;
  shakeBtn.textContent = shakeEnabled ? "Shake: ON" : "Shake: OFF";
});

function resize() {
  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;
}
window.addEventListener("resize", resize);
resize();

function spawnSingleItem() {
  const isBomb = Math.random() < CFG.BOMB_CHANCE;
  if (isBomb) {
    const x = Math.random() * (canvas.width - 160) + 80;
    const y = canvas.height + 40;
    const vx = (canvas.width / 2 - x) * (0.25 + Math.random() * 0.4) + (Math.random() - 0.5) * 120;
    const vy = -(Math.sqrt(2 * 980 * (canvas.height * (0.58 + Math.random() * 0.25))));
    items.push({
      isBomb: true,
      radius: 34,
      x,
      y,
      vx,
      vy,
      angle: 0,
      spin: (Math.random() - 0.5) * 3,
      age: 0,
      sliced: false,
    });
    return;
  }

  const spec = CFG.FRUITS[Math.floor(Math.random() * CFG.FRUITS.length)];
  const isGolden = Math.random() < CFG.GOLDEN_CHANCE;
  const scale = 0.88 + Math.random() * 0.26;
  const radius = spec.radius * scale;
  const x = Math.random() * (canvas.width - 160) + 80;
  const y = canvas.height + radius;
  const vx = (canvas.width / 2 - x) * (0.28 + Math.random() * 0.42) + (Math.random() - 0.5) * 150;
  const vy = -(Math.sqrt(2 * 980 * (canvas.height * (0.6 + Math.random() * 0.28))));
  const spin = spec.spinMin + Math.random() * (spec.spinMax - spec.spinMin);

  items.push({
    ...spec,
    isBomb: false,
    isGolden,
    points: isGolden ? 5 : spec.points,
    radius,
    x,
    y,
    vx,
    vy,
    angle: Math.random() * Math.PI * 2,
    spin,
    sliced: false,
  });
}

function spawnWave() {
  const count = Math.random() < 0.45 ? 1 : Math.floor(Math.random() * 3) + 2;
  for (let i = 0; i < count; i++) {
    spawnSingleItem();
  }
}

function addTrailPoint(x, y) {
  const prev = trail[trail.length - 1];
  if (prev) {
    knifePos.angle = Math.atan2(y - prev.y, x - prev.x);
  }
  knifePos.x = x;
  knifePos.y = y;
  knifePos.active = true;
  trail.push({ x, y, age: 0 });
  if (trail.length > 18) trail.shift();
}

function createSplash(x, y, color) {
  const count = reducedMotion ? 4 : 14;
  for (let i = 0; i < count; i++) {
    if (particles.length >= CFG.MAX_PARTICLES) particles.shift();
    const angle = Math.random() * Math.PI * 2;
    const speed = 90 + Math.random() * 240;
    particles.push({
      x,
      y,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed,
      radius: 3 + Math.random() * 5,
      color,
      life: 0.48,
    });
  }
}

function createHalves(item) {
  for (const side of [-1, 1]) {
    if (halves.length >= CFG.MAX_HALVES) halves.shift();
    halves.push({
      x: item.x + side * 8,
      y: item.y,
      vx: item.vx + side * (90 + Math.random() * 60),
      vy: item.vy - 40,
      radius: item.radius,
      outer: item.isGolden ? "#ffd700" : item.outer,
      flesh: item.isGolden ? "#fff3b0" : item.flesh,
      seed: item.seed,
      angle: item.angle,
      spin: side * (2.5 + Math.random() * 2),
      side,
    });
  }
}

function createPopup(x, y, text, color) {
  popups.push({ x, y, text, color, life: 0.8 });
}

function endRound() {
  gameOver = true;
  finalScoreEl.textContent = String(score);
  if (score >= CFG.TARGET_SCORE) {
    gameOverTitleEl.textContent = "You Win a Prize!";
  } else {
    gameOverTitleEl.textContent = `Time's Up! Need ${CFG.TARGET_SCORE}`;
  }
  gameOverOverlay.classList.remove("hidden");
}

function checkSlice(x1, y1, x2, y2) {
  if (!started || gameOver) return;
  for (const item of items) {
    if (item.sliced) continue;
    const dx = item.x - x2;
    const dy = item.y - y2;
    if (dx * dx + dy * dy <= item.radius * item.radius) {
      item.sliced = true;

      if (item.isBomb) {
        score = Math.max(0, score - 25);
        scoreEl.textContent = score;
        createSplash(item.x, item.y, "#ff3444");
        createPopup(item.x, item.y - 12, "-25 BOOM!", "#ff3444");
        if (shakeEnabled && !reducedMotion) shakeTime = 0.35;
        continue;
      }

      swipeCombo += 1;
      score += item.points;
      scoreEl.textContent = score;
      if (score > bestScore) {
        bestScore = score;
        bestScoreEl.textContent = bestScore;
        localStorage.setItem(BEST_SCORE_KEY, String(bestScore));
      }

      createSplash(item.x, item.y, item.isGolden ? "#ffd700" : item.flesh);
      createHalves(item);
      createPopup(item.x, item.y - 10, `+${item.points}`, item.isGolden ? "#ffd700" : "#ffffff");

      if (swipeCombo === 2) {
        createPopup(item.x, item.y - 44, "Nice!", "#4ade80");
      } else if (swipeCombo === 3) {
        createPopup(item.x, item.y - 44, "Great!", "#38bdf8");
      } else if (swipeCombo >= 4) {
        createPopup(item.x, item.y - 44, `Combo x${swipeCombo}!`, "#ff4d8d");
      }
    }
  }
}

canvas.addEventListener("pointerdown", (e) => {
  pointerDown = true;
  swipeCombo = 0;
  addTrailPoint(e.clientX, e.clientY);
});

canvas.addEventListener("pointermove", (e) => {
  const prev = trail[trail.length - 1];
  const dx = e.clientX - knifePos.x;
  const dy = e.clientY - knifePos.y;
  if (dx * dx + dy * dy > 4) {
    knifePos.angle = Math.atan2(dy, dx);
  }
  knifePos.x = e.clientX;
  knifePos.y = e.clientY;
  knifePos.active = true;

  if (!pointerDown) return;
  addTrailPoint(e.clientX, e.clientY);
  if (prev) checkSlice(prev.x, prev.y, e.clientX, e.clientY);
});

function resetPointer() {
  pointerDown = false;
  swipeCombo = 0;
}

window.addEventListener("pointerup", resetPointer);
window.addEventListener("pointercancel", resetPointer);
window.addEventListener("blur", resetPointer);

function startGame() {
  started = true;
  score = 0;
  timeLeft = CFG.ROUND_DURATION;
  gameOver = false;
  shakeTime = 0;
  swipeCombo = 0;
  items.length = 0;
  halves.length = 0;
  particles.length = 0;
  popups.length = 0;
  trail.length = 0;
  scoreEl.textContent = "0";
  timeLeftEl.textContent = String(CFG.ROUND_DURATION);
  startOverlay.classList.add("hidden");
  gameOverOverlay.classList.add("hidden");
}

playBtn.addEventListener("click", startGame);
playAgainBtn.addEventListener("click", startGame);
restartBtn.addEventListener("click", startGame);

webcamBtn.addEventListener("click", async () => {
  if (typeof Hands === "undefined" || typeof Camera === "undefined") {
    alert("MediaPipe Hands failed to load. You can still play with mouse or touch!");
    return;
  }
  try {
    videoEl.style.display = "block";
    const hands = new Hands({
      locateFile: (file) => `https://cdn.jsdelivr.net/npm/@mediapipe/hands/${file}`,
    });
    hands.setOptions({
      maxNumHands: 1,
      modelComplexity: 0,
      minDetectionConfidence: 0.6,
      minTrackingConfidence: 0.6,
    });
    hands.onResults((results) => {
      if (results.multiHandLandmarks && results.multiHandLandmarks.length > 0) {
        const tip = results.multiHandLandmarks[0][8];
        const x = (1 - tip.x) * canvas.width;
        const y = tip.y * canvas.height;
        const prev = trail[trail.length - 1];
        addTrailPoint(x, y);
        if (prev) checkSlice(prev.x, prev.y, x, y);
      }
    });
    const camera = new Camera(videoEl, {
      onFrame: async () => {
        await hands.send({ image: videoEl });
      },
      width: 640,
      height: 480,
    });
    await camera.start();
    webcamBtn.textContent = "Webcam Active";
    webcamBtn.disabled = true;
  } catch (err) {
    videoEl.style.display = "none";
    alert("Could not access webcam: " + err.message);
  }
});

function update(dt) {
  glintPhase = (glintPhase + dt * 2.2) % 1;
  if (shakeTime > 0) shakeTime = Math.max(0, shakeTime - dt);

  if (started && !gameOver) {
    timeLeft = Math.max(0, timeLeft - dt);
    timeLeftEl.textContent = String(Math.ceil(timeLeft));
    if (timeLeft <= 0) endRound();

    spawnTimer -= dt;
    if (spawnTimer <= 0) {
      spawnWave();
      spawnTimer = 0.9 + Math.random() * 0.7;
    }
  }

  for (let i = items.length - 1; i >= 0; i--) {
    const it = items[i];
    it.x += it.vx * dt;
    it.y += it.vy * dt;
    it.vy += 980 * dt;
    it.angle += it.spin * dt;
    if (it.isBomb) it.age += dt;
    if (it.sliced || it.y > canvas.height + 120) items.splice(i, 1);
  }

  for (let i = halves.length - 1; i >= 0; i--) {
    const h = halves[i];
    h.x += h.vx * dt;
    h.y += h.vy * dt;
    h.vy += 980 * dt;
    h.angle += h.spin * dt;
    if (h.y > canvas.height + 120) halves.splice(i, 1);
  }

  for (let i = particles.length - 1; i >= 0; i--) {
    const p = particles[i];
    p.x += p.vx * dt;
    p.y += p.vy * dt;
    p.vy += 600 * dt;
    p.life -= dt;
    if (p.life <= 0) particles.splice(i, 1);
  }

  for (let i = popups.length - 1; i >= 0; i--) {
    const pop = popups[i];
    pop.y -= 48 * dt;
    pop.life -= dt;
    if (pop.life <= 0) popups.splice(i, 1);
  }

  for (let i = trail.length - 1; i >= 0; i--) {
    trail[i].age += dt;
    if (trail[i].age > 0.16) trail.splice(i, 1);
  }
}

function drawBomb(it) {
  ctx.save();
  ctx.translate(it.x, it.y);
  ctx.rotate(it.angle);

  const flashRed = Math.sin(it.age * 16) > 0.2;
  ctx.beginPath();
  ctx.arc(0, 0, it.radius, 0, Math.PI * 2);
  ctx.fillStyle = flashRed ? "#5c141c" : "#1f242d";
  ctx.fill();
  ctx.lineWidth = 4;
  ctx.strokeStyle = flashRed ? "#ff3444" : "#111318";
  ctx.stroke();

  // Fuse
  ctx.beginPath();
  ctx.moveTo(0, -it.radius + 4);
  ctx.quadraticCurveTo(10, -it.radius - 12, 18, -it.radius - 8);
  ctx.strokeStyle = "#d4a373";
  ctx.lineWidth = 4;
  ctx.stroke();

  // Spark
  ctx.beginPath();
  ctx.arc(18, -it.radius - 8, 5 + Math.sin(it.age * 30) * 2, 0, Math.PI * 2);
  ctx.fillStyle = "#ffd60a";
  ctx.fill();

  ctx.restore();
}

function drawHalf(h) {
  ctx.save();
  ctx.translate(h.x, h.y);
  ctx.rotate(h.angle);
  ctx.beginPath();
  ctx.arc(0, 0, h.radius, h.side > 0 ? -Math.PI / 2 : Math.PI / 2, h.side > 0 ? Math.PI / 2 : (Math.PI * 3) / 2);
  ctx.closePath();
  ctx.fillStyle = h.flesh;
  ctx.fill();
  ctx.lineWidth = 5;
  ctx.strokeStyle = h.outer;
  ctx.stroke();

  ctx.fillStyle = h.seed;
  for (let i = -1; i <= 1; i++) {
    ctx.beginPath();
    ctx.arc(h.side * h.radius * 0.42, i * 9, 2.5, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

function drawKnife() {
  if (!knifePos.active) return;
  ctx.save();
  ctx.translate(knifePos.x, knifePos.y);
  ctx.rotate(knifePos.angle + Math.PI / 4);

  // Blade
  const grad = ctx.createLinearGradient(-6, -42, 10, 6);
  grad.addColorStop(0, "#ffffff");
  grad.addColorStop(0.5, "#cbd5e1");
  grad.addColorStop(1, "#64748b");
  ctx.beginPath();
  ctx.moveTo(0, -44);
  ctx.quadraticCurveTo(12, -20, 8, 6);
  ctx.lineTo(-4, 6);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = "#334155";
  ctx.stroke();

  // Moving glint
  const gy = -38 + glintPhase * 40;
  ctx.beginPath();
  ctx.arc(3, gy, 2.5, 0, Math.PI * 2);
  ctx.fillStyle = "rgba(255,255,255,0.9)";
  ctx.fill();

  // Handle
  ctx.fillStyle = "#5c3a21";
  ctx.fillRect(-3, 6, 10, 22);
  ctx.restore();
}

function draw() {
  ctx.save();
  if (shakeTime > 0) {
    ctx.translate((Math.random() - 0.5) * 12, (Math.random() - 0.5) * 12);
  }
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  for (const it of items) {
    if (it.isBomb) {
      drawBomb(it);
      continue;
    }
    ctx.save();
    ctx.translate(it.x, it.y);
    ctx.rotate(it.angle);
    if (it.isGolden) {
      ctx.shadowColor = "#ffd700";
      ctx.shadowBlur = 22;
    }
    const img = fruitImages[it.id];
    if (img && img.complete) {
      ctx.drawImage(img, -it.radius, -it.radius, it.radius * 2, it.radius * 2);
    }
    ctx.restore();
  }

  for (const h of halves) drawHalf(h);

  for (const p of particles) {
    ctx.globalAlpha = Math.max(0, p.life * 2);
    ctx.beginPath();
    ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
    ctx.fillStyle = p.color;
    ctx.fill();
  }
  ctx.globalAlpha = 1;

  for (const pop of popups) {
    ctx.globalAlpha = Math.max(0, pop.life * 1.3);
    ctx.font = "bold 28px Fredoka, system-ui";
    ctx.textAlign = "center";
    ctx.lineWidth = 4;
    ctx.strokeStyle = "rgba(0, 0, 0, 0.55)";
    ctx.strokeText(pop.text, pop.x, pop.y);
    ctx.fillStyle = pop.color;
    ctx.fillText(pop.text, pop.x, pop.y);
  }
  ctx.globalAlpha = 1;

  if (trail.length > 1) {
    for (let i = 1; i < trail.length; i++) {
      const t = i / trail.length;
      ctx.beginPath();
      ctx.moveTo(trail[i - 1].x, trail[i - 1].y);
      ctx.lineTo(trail[i].x, trail[i].y);
      ctx.strokeStyle = `rgba(241, 245, 249, ${t * 0.85})`;
      ctx.lineWidth = t * 6;
      ctx.lineCap = "round";
      if (!reducedMotion) {
        ctx.shadowColor = "rgba(255,255,255,0.6)";
        ctx.shadowBlur = 6;
      }
      ctx.stroke();
    }
    ctx.shadowBlur = 0;
  }

  drawKnife();
  ctx.restore();
}

function loop(now) {
  const dt = Math.min(0.05, (now - lastTime) / 1000);
  lastTime = now;
  update(dt);
  draw();
  requestAnimationFrame(loop);
}

requestAnimationFrame(loop);
