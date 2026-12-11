const canvas = document.getElementById("gameCanvas");
const ctx = canvas.getContext("2d");

const scoreEl = document.getElementById("score");
const bestScoreEl = document.getElementById("bestScore");
const timeLeftEl = document.getElementById("timeLeft");
const webcamBtn = document.getElementById("webcamBtn");
const restartBtn = document.getElementById("restartBtn");
const videoEl = document.getElementById("webcamVideo");

const ROUND_DURATION = 60;
const BEST_SCORE_KEY = "finger_fruit_ninja_best";

const FRUIT_TYPES = [
  { name: "Watermelon", radius: 42, color: "#1c8a34", inner: "#f63456", points: 15 },
  { name: "Orange", radius: 34, color: "#ff8c00", inner: "#ffb703", points: 10 },
  { name: "Apple", radius: 32, color: "#e63946", inner: "#fff1d0", points: 10 },
  { name: "Lemon", radius: 30, color: "#ffd60a", inner: "#fff3b0", points: 12 },
  { name: "Bomb", radius: 34, color: "#22222b", inner: "#ff3444", points: -25, isBomb: true },
];

let score = 0;
let bestScore = Number(localStorage.getItem(BEST_SCORE_KEY) || 0);
let timeLeft = ROUND_DURATION;
let gameOver = false;
let lastTime = performance.now();
let spawnTimer = 0;

const items = [];
const particles = [];
const trail = [];
let pointerDown = false;

bestScoreEl.textContent = bestScore;

function resize() {
  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;
}
window.addEventListener("resize", resize);
resize();

function spawnItem() {
  const isBomb = Math.random() < 0.16;
  const spec = isBomb
    ? FRUIT_TYPES[FRUIT_TYPES.length - 1]
    : FRUIT_TYPES[Math.floor(Math.random() * (FRUIT_TYPES.length - 1))];

  const x = Math.random() * (canvas.width - 160) + 80;
  const y = canvas.height + spec.radius;
  const vx = (canvas.width / 2 - x) * (0.3 + Math.random() * 0.4) + (Math.random() - 0.5) * 140;
  const vy = -(Math.sqrt(2 * 980 * (canvas.height * (0.62 + Math.random() * 0.25))));

  items.push({
    ...spec,
    x,
    y,
    vx,
    vy,
    sliced: false,
  });
}

function addTrailPoint(x, y) {
  trail.push({ x, y, age: 0 });
  if (trail.length > 24) trail.shift();
}

function createSplash(x, y, color) {
  for (let i = 0; i < 14; i++) {
    const angle = Math.random() * Math.PI * 2;
    const speed = 80 + Math.random() * 240;
    particles.push({
      x,
      y,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed,
      radius: 3 + Math.random() * 5,
      color,
      life: 0.5,
    });
  }
}

function checkSlice(x1, y1, x2, y2) {
  if (gameOver) return;
  for (const item of items) {
    if (item.sliced) continue;
    const dx = item.x - x2;
    const dy = item.y - y2;
    if (dx * dx + dy * dy <= item.radius * item.radius) {
      item.sliced = true;
      score = Math.max(0, score + item.points);
      scoreEl.textContent = score;
      if (score > bestScore) {
        bestScore = score;
        bestScoreEl.textContent = bestScore;
        localStorage.setItem(BEST_SCORE_KEY, String(bestScore));
      }
      createSplash(item.x, item.y, item.inner);
    }
  }
}

canvas.addEventListener("pointerdown", (e) => {
  pointerDown = true;
  addTrailPoint(e.clientX, e.clientY);
});

canvas.addEventListener("pointermove", (e) => {
  if (!pointerDown) return;
  const prev = trail[trail.length - 1];
  addTrailPoint(e.clientX, e.clientY);
  if (prev) checkSlice(prev.x, prev.y, e.clientX, e.clientY);
});

window.addEventListener("pointerup", () => {
  pointerDown = false;
});

function restartGame() {
  score = 0;
  timeLeft = ROUND_DURATION;
  gameOver = false;
  items.length = 0;
  particles.length = 0;
  trail.length = 0;
  scoreEl.textContent = "0";
  timeLeftEl.textContent = String(ROUND_DURATION);
}
restartBtn.addEventListener("click", restartGame);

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
  if (!gameOver) {
    timeLeft = Math.max(0, timeLeft - dt);
    timeLeftEl.textContent = String(Math.ceil(timeLeft));
    if (timeLeft <= 0) {
      gameOver = true;
    }

    spawnTimer -= dt;
    if (spawnTimer <= 0) {
      spawnItem();
      spawnTimer = 0.55 + Math.random() * 0.6;
    }
  }

  for (let i = items.length - 1; i >= 0; i--) {
    const it = items[i];
    it.x += it.vx * dt;
    it.y += it.vy * dt;
    it.vy += 980 * dt;
    if (it.sliced || it.y > canvas.height + 100) {
      items.splice(i, 1);
    }
  }

  for (let i = particles.length - 1; i >= 0; i--) {
    const p = particles[i];
    p.x += p.vx * dt;
    p.y += p.vy * dt;
    p.vy += 600 * dt;
    p.life -= dt;
    if (p.life <= 0) particles.splice(i, 1);
  }

  for (let i = trail.length - 1; i >= 0; i--) {
    trail[i].age += dt;
    if (trail[i].age > 0.22) trail.splice(i, 1);
  }
}

function draw() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  for (const it of items) {
    ctx.beginPath();
    ctx.arc(it.x, it.y, it.radius, 0, Math.PI * 2);
    ctx.fillStyle = it.color;
    ctx.fill();
    ctx.lineWidth = 3;
    ctx.strokeStyle = it.isBomb ? "#ff3444" : "rgba(255,255,255,0.25)";
    ctx.stroke();

    if (it.isBomb) {
      ctx.fillStyle = "#ff3444";
      ctx.font = "bold 16px system-ui";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("BOMB", it.x, it.y);
    }
  }

  for (const p of particles) {
    ctx.globalAlpha = Math.max(0, p.life * 2);
    ctx.beginPath();
    ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
    ctx.fillStyle = p.color;
    ctx.fill();
  }
  ctx.globalAlpha = 1;

  if (trail.length > 1) {
    ctx.beginPath();
    ctx.moveTo(trail[0].x, trail[0].y);
    for (let i = 1; i < trail.length; i++) {
      ctx.lineTo(trail[i].x, trail[i].y);
    }
    ctx.strokeStyle = "#00f5d4";
    ctx.lineWidth = 5;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.stroke();
  }

  if (gameOver) {
    ctx.fillStyle = "rgba(16, 11, 30, 0.72)";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 48px system-ui";
    ctx.textAlign = "center";
    ctx.fillText("Time's Up!", canvas.width / 2, canvas.height / 2 - 20);
    ctx.font = "24px system-ui";
    ctx.fillStyle = "#00f5d4";
    ctx.fillText(`Final Score: ${score}  (Click Restart)`, canvas.width / 2, canvas.height / 2 + 28);
  }
}

function loop(now) {
  const dt = Math.min(0.05, (now - lastTime) / 1000);
  lastTime = now;
  update(dt);
  draw();
  requestAnimationFrame(loop);
}

requestAnimationFrame(loop);
