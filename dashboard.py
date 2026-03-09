"""
Dashboard — Real-time web dashboard for monitoring the bot pipeline.

Features:
- Real-time log streaming via WebSocket
- Pipeline stage visualization (text → images → slides → publish)
- Processing statistics
- Beautiful dark-mode UI
"""

import asyncio
import json
import logging
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from aiohttp import web

import config

logger = logging.getLogger(__name__)

# ─── Dashboard State ──────────────────────────────────────────

class DashboardState:
    """Centralized state for the dashboard."""
    
    def __init__(self):
        self.logs: deque = deque(maxlen=500)
        self.websockets: list[web.WebSocketResponse] = []
        self.stats = {
            "total_requests": 0,
            "total_slides_generated": 0,
            "total_published": 0,
            "total_errors": 0,
            "uptime_start": time.time(),
        }
        self.pipeline = {
            "status": "idle",  # idle, processing, done, error
            "current_stage": None,
            "stages": {
                "text_processing": {"status": "idle", "detail": "", "progress": 0},
                "image_generation": {"status": "idle", "detail": "", "progress": 0},
                "slide_composition": {"status": "idle", "detail": "", "progress": 0},
                "review": {"status": "idle", "detail": "", "progress": 0},
                "publishing": {"status": "idle", "detail": "", "progress": 0},
            },
        }
        self.last_request = {
            "text": "",
            "title": "",
            "blocks_count": 0,
            "timestamp": None,
        }
    
    def reset_pipeline(self):
        for stage in self.pipeline["stages"].values():
            stage["status"] = "idle"
            stage["detail"] = ""
            stage["progress"] = 0
        self.pipeline["status"] = "idle"
        self.pipeline["current_stage"] = None
    
    def update_stage(self, stage: str, status: str, detail: str = "", progress: int = 0):
        if stage in self.pipeline["stages"]:
            self.pipeline["stages"][stage] = {
                "status": status,
                "detail": detail,
                "progress": progress,
            }
            self.pipeline["current_stage"] = stage
            self.pipeline["status"] = status
            asyncio.ensure_future(self.broadcast({
                "type": "pipeline",
                "data": self.pipeline,
            }))
    
    def update_stats(self, **kwargs):
        self.stats.update(kwargs)
        asyncio.ensure_future(self.broadcast({
            "type": "stats",
            "data": self.get_stats(),
        }))
    
    def get_stats(self) -> dict:
        uptime = int(time.time() - self.stats["uptime_start"])
        hours, remainder = divmod(uptime, 3600)
        minutes, seconds = divmod(remainder, 60)
        return {
            **self.stats,
            "uptime": f"{hours:02d}:{minutes:02d}:{seconds:02d}",
        }
    
    async def broadcast(self, message: dict):
        dead = []
        for ws in self.websockets:
            try:
                await ws.send_json(message)
            except (ConnectionResetError, ConnectionError):
                dead.append(ws)
        for ws in dead:
            self.websockets.remove(ws)


# Global state instance
dashboard = DashboardState()


# ─── WebSocket Log Handler ────────────────────────────────────

class WebSocketLogHandler(logging.Handler):
    """Custom logging handler that sends logs to WebSocket clients."""
    
    LEVEL_COLORS = {
        "DEBUG": "#6b7280",
        "INFO": "#3b82f6",
        "WARNING": "#f59e0b",
        "ERROR": "#ef4444",
        "CRITICAL": "#dc2626",
    }
    
    def emit(self, record):
        try:
            log_entry = {
                "type": "log",
                "data": {
                    "timestamp": datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:-3],
                    "level": record.levelname,
                    "logger": record.name,
                    "message": self.format(record),
                    "color": self.LEVEL_COLORS.get(record.levelname, "#9ca3af"),
                },
            }
            
            dashboard.logs.append(log_entry["data"])
            
            if dashboard.websockets:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(dashboard.broadcast(log_entry))
        except Exception:
            pass


def setup_dashboard_logging():
    """Attach the WebSocket log handler to all loggers."""
    handler = WebSocketLogHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    
    root = logging.getLogger()
    root.addHandler(handler)


# ─── HTTP Routes ──────────────────────────────────────────────

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Instagram Bot — Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root {
    --bg-primary: #0a0a0f;
    --bg-secondary: #12121a;
    --bg-card: #1a1a2e;
    --bg-card-hover: #1f1f35;
    --border: #2a2a40;
    --text-primary: #e4e4e7;
    --text-secondary: #9ca3af;
    --text-muted: #6b7280;
    --accent: #8b5cf6;
    --accent-glow: rgba(139, 92, 246, 0.15);
    --success: #10b981;
    --warning: #f59e0b;
    --error: #ef4444;
    --info: #3b82f6;
    --gradient-1: linear-gradient(135deg, #8b5cf6, #6366f1);
    --gradient-2: linear-gradient(135deg, #10b981, #059669);
    --gradient-3: linear-gradient(135deg, #f59e0b, #d97706);
    --gradient-4: linear-gradient(135deg, #ef4444, #dc2626);
  }

  * { margin: 0; padding: 0; box-sizing: border-box; }

  body {
    font-family: 'Inter', -apple-system, sans-serif;
    background: var(--bg-primary);
    color: var(--text-primary);
    min-height: 100vh;
    overflow-x: hidden;
  }

  /* ── Header ─────────────────────── */
  .header {
    background: var(--bg-secondary);
    border-bottom: 1px solid var(--border);
    padding: 16px 32px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    position: sticky;
    top: 0;
    z-index: 100;
    backdrop-filter: blur(12px);
  }

  .header-left {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .logo {
    width: 40px;
    height: 40px;
    background: var(--gradient-1);
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 20px;
    box-shadow: 0 4px 15px rgba(139, 92, 246, 0.3);
  }

  .header h1 {
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.3px;
  }

  .header h1 span {
    color: var(--accent);
  }

  .connection-badge {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 14px;
    border-radius: 20px;
    font-size: 12px;
    font-weight: 500;
    background: rgba(16, 185, 129, 0.1);
    color: var(--success);
    border: 1px solid rgba(16, 185, 129, 0.2);
  }

  .connection-badge.disconnected {
    background: rgba(239, 68, 68, 0.1);
    color: var(--error);
    border-color: rgba(239, 68, 68, 0.2);
  }

  .pulse-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--success);
    animation: pulse 2s infinite;
  }

  .disconnected .pulse-dot {
    background: var(--error);
    animation: none;
  }

  @keyframes pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.5; transform: scale(0.85); }
  }

  /* ── Main Layout ────────────────── */
  .main { padding: 24px 32px; }

  /* ── Stats Row ──────────────────── */
  .stats-row {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 16px;
    margin-bottom: 24px;
  }

  .stat-card {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 20px 24px;
    position: relative;
    overflow: hidden;
    transition: all 0.3s ease;
  }

  .stat-card:hover {
    background: var(--bg-card-hover);
    transform: translateY(-2px);
    box-shadow: 0 8px 30px rgba(0, 0, 0, 0.3);
  }

  .stat-card::before {
    content: '';
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 3px;
    border-radius: 16px 16px 0 0;
  }

  .stat-card:nth-child(1)::before { background: var(--gradient-1); }
  .stat-card:nth-child(2)::before { background: var(--gradient-2); }
  .stat-card:nth-child(3)::before { background: var(--gradient-3); }
  .stat-card:nth-child(4)::before { background: var(--gradient-4); }

  .stat-label {
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 1px;
    color: var(--text-muted);
    margin-bottom: 8px;
  }

  .stat-value {
    font-size: 32px;
    font-weight: 700;
    letter-spacing: -1px;
  }

  .stat-card:nth-child(1) .stat-value { color: var(--accent); }
  .stat-card:nth-child(2) .stat-value { color: var(--success); }
  .stat-card:nth-child(3) .stat-value { color: var(--warning); }
  .stat-card:nth-child(4) .stat-value { color: var(--error); }

  /* ── Grid Layout ────────────────── */
  .grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 24px;
  }

  .card {
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: 16px;
    overflow: hidden;
  }

  .card-header {
    padding: 16px 24px;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .card-header h2 {
    font-size: 14px;
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .card-body { padding: 20px 24px; }

  /* ── Pipeline ───────────────────── */
  .pipeline-card { grid-column: 1; }

  .pipeline-stages { display: flex; flex-direction: column; gap: 12px; }

  .stage {
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 14px 18px;
    background: var(--bg-secondary);
    border-radius: 12px;
    border: 1px solid transparent;
    transition: all 0.3s ease;
  }

  .stage.active {
    border-color: var(--accent);
    background: var(--accent-glow);
    box-shadow: 0 0 20px rgba(139, 92, 246, 0.1);
  }

  .stage.done { border-color: rgba(16, 185, 129, 0.3); }
  .stage.error { border-color: rgba(239, 68, 68, 0.3); }

  .stage-icon {
    width: 38px;
    height: 38px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
    flex-shrink: 0;
    background: var(--bg-card);
  }

  .stage.active .stage-icon {
    background: var(--accent);
    box-shadow: 0 4px 12px rgba(139, 92, 246, 0.4);
  }

  .stage.done .stage-icon { background: var(--success); }
  .stage.error .stage-icon { background: var(--error); }

  .stage-info { flex: 1; min-width: 0; }

  .stage-name {
    font-size: 13px;
    font-weight: 600;
    margin-bottom: 2px;
  }

  .stage-detail {
    font-size: 11px;
    color: var(--text-muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .stage-progress-bar {
    width: 60px;
    height: 4px;
    background: var(--bg-card);
    border-radius: 2px;
    overflow: hidden;
    flex-shrink: 0;
  }

  .stage-progress-fill {
    height: 100%;
    border-radius: 2px;
    background: var(--accent);
    transition: width 0.5s ease;
  }

  .stage.done .stage-progress-fill { background: var(--success); width: 100% !important; }

  @keyframes progress-pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.5; }
  }

  .stage.active .stage-progress-fill {
    animation: progress-pulse 1.5s infinite;
  }

  /* ── Logs ────────────────────────── */
  .logs-card { grid-column: 2; grid-row: 1 / 3; }

  .log-controls {
    display: flex;
    gap: 6px;
  }

  .log-btn {
    padding: 4px 10px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: var(--bg-secondary);
    color: var(--text-secondary);
    font-size: 11px;
    cursor: pointer;
    transition: all 0.2s;
    font-family: inherit;
  }

  .log-btn:hover { background: var(--bg-card-hover); color: var(--text-primary); }
  .log-btn.active { background: var(--accent); color: white; border-color: var(--accent); }

  .logs-container {
    height: 520px;
    overflow-y: auto;
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    line-height: 1.7;
    padding: 4px 0;
  }

  .logs-container::-webkit-scrollbar { width: 6px; }
  .logs-container::-webkit-scrollbar-track { background: transparent; }
  .logs-container::-webkit-scrollbar-thumb {
    background: var(--border);
    border-radius: 3px;
  }

  .log-entry {
    padding: 2px 0;
    display: flex;
    gap: 10px;
    animation: fadeIn 0.2s ease;
  }

  @keyframes fadeIn {
    from { opacity: 0; transform: translateY(-4px); }
    to { opacity: 1; transform: translateY(0); }
  }

  .log-time { color: var(--text-muted); flex-shrink: 0; }

  .log-level {
    flex-shrink: 0;
    width: 55px;
    text-align: right;
    font-weight: 600;
  }

  .log-source {
    color: var(--text-muted);
    flex-shrink: 0;
    width: 140px;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .log-msg { color: var(--text-primary); word-break: break-word; }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    height: 100%;
    color: var(--text-muted);
    font-size: 14px;
    gap: 8px;
  }

  .empty-state-icon { font-size: 40px; opacity: 0.3; }

  /* ── Last Request Card ──────────── */
  .request-card { grid-column: 1; }

  .request-text {
    font-size: 13px;
    line-height: 1.6;
    color: var(--text-secondary);
    max-height: 120px;
    overflow-y: auto;
    padding: 12px 16px;
    background: var(--bg-secondary);
    border-radius: 10px;
    border: 1px solid var(--border);
  }

  .request-meta {
    display: flex;
    gap: 16px;
    margin-top: 12px;
    font-size: 12px;
    color: var(--text-muted);
  }

  .request-meta span {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  /* ── Responsive ─────────────────── */
  @media (max-width: 900px) {
    .stats-row { grid-template-columns: repeat(2, 1fr); }
    .grid { grid-template-columns: 1fr; }
    .logs-card { grid-column: 1; grid-row: auto; }
    .main { padding: 16px; }
    .header { padding: 12px 16px; }
  }
</style>
</head>
<body>

<header class="header">
  <div class="header-left">
    <div class="logo">📸</div>
    <h1>Instagram Bot <span>Dashboard</span></h1>
  </div>
  <div class="connection-badge" id="connectionBadge">
    <div class="pulse-dot"></div>
    <span id="connectionText">Підключення...</span>
  </div>
</header>

<main class="main">

  <!-- Stats -->
  <div class="stats-row">
    <div class="stat-card">
      <div class="stat-label">Запитів</div>
      <div class="stat-value" id="statRequests">0</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Слайдів створено</div>
      <div class="stat-value" id="statSlides">0</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Аптайм</div>
      <div class="stat-value" id="statUptime">00:00:00</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Помилок</div>
      <div class="stat-value" id="statErrors">0</div>
    </div>
  </div>

  <div class="grid">

    <!-- Pipeline -->
    <div class="card pipeline-card">
      <div class="card-header">
        <h2>⚡ Конвеєр обробки</h2>
        <span style="font-size:12px;color:var(--text-muted)" id="pipelineStatus">Очікування</span>
      </div>
      <div class="card-body">
        <div class="pipeline-stages">
          <div class="stage" id="stage-text_processing">
            <div class="stage-icon">📝</div>
            <div class="stage-info">
              <div class="stage-name">Обробка тексту</div>
              <div class="stage-detail" id="detail-text_processing">Gemini 2.0 Flash</div>
            </div>
            <div class="stage-progress-bar">
              <div class="stage-progress-fill" id="progress-text_processing" style="width:0%"></div>
            </div>
          </div>
          <div class="stage" id="stage-image_generation">
            <div class="stage-icon">🎨</div>
            <div class="stage-info">
              <div class="stage-name">Генерація фонів</div>
              <div class="stage-detail" id="detail-image_generation">Pollinations.ai</div>
            </div>
            <div class="stage-progress-bar">
              <div class="stage-progress-fill" id="progress-image_generation" style="width:0%"></div>
            </div>
          </div>
          <div class="stage" id="stage-slide_composition">
            <div class="stage-icon">🖼️</div>
            <div class="stage-info">
              <div class="stage-name">Композиція слайдів</div>
              <div class="stage-detail" id="detail-slide_composition">Pillow</div>
            </div>
            <div class="stage-progress-bar">
              <div class="stage-progress-fill" id="progress-slide_composition" style="width:0%"></div>
            </div>
          </div>
          <div class="stage" id="stage-review">
            <div class="stage-icon">👁️</div>
            <div class="stage-info">
              <div class="stage-name">Перегляд</div>
              <div class="stage-detail" id="detail-review">Telegram</div>
            </div>
            <div class="stage-progress-bar">
              <div class="stage-progress-fill" id="progress-review" style="width:0%"></div>
            </div>
          </div>
          <div class="stage" id="stage-publishing">
            <div class="stage-icon">🚀</div>
            <div class="stage-info">
              <div class="stage-name">Публікація</div>
              <div class="stage-detail" id="detail-publishing">Instagram API</div>
            </div>
            <div class="stage-progress-bar">
              <div class="stage-progress-fill" id="progress-publishing" style="width:0%"></div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Logs -->
    <div class="card logs-card">
      <div class="card-header">
        <h2>📋 Логи</h2>
        <div class="log-controls">
          <button class="log-btn active" data-filter="all" onclick="setLogFilter('all', this)">Всі</button>
          <button class="log-btn" data-filter="INFO" onclick="setLogFilter('INFO', this)">INFO</button>
          <button class="log-btn" data-filter="WARNING" onclick="setLogFilter('WARNING', this)">WARN</button>
          <button class="log-btn" data-filter="ERROR" onclick="setLogFilter('ERROR', this)">ERR</button>
          <button class="log-btn" onclick="clearLogs()">🗑️</button>
        </div>
      </div>
      <div class="card-body" style="padding:12px 16px;">
        <div class="logs-container" id="logsContainer">
          <div class="empty-state">
            <div class="empty-state-icon">📋</div>
            <div>Логи з'являться тут</div>
          </div>
        </div>
      </div>
    </div>

    <!-- Last Request -->
    <div class="card request-card">
      <div class="card-header">
        <h2>📨 Останній запит</h2>
      </div>
      <div class="card-body">
        <div class="request-text" id="lastRequestText">
          Ще немає запитів. Надішліть текст боту в Telegram.
        </div>
        <div class="request-meta">
          <span id="lastRequestTitle">📌 —</span>
          <span id="lastRequestBlocks">📊 —</span>
          <span id="lastRequestTime">🕐 —</span>
        </div>
      </div>
    </div>

  </div>
</main>

<script>
const WS_URL = `ws://${location.host}/ws`;
let ws;
let logFilter = 'all';
let autoScroll = true;

function connect() {
  ws = new WebSocket(WS_URL);

  ws.onopen = () => {
    document.getElementById('connectionBadge').classList.remove('disconnected');
    document.getElementById('connectionText').textContent = 'Підключено';
  };

  ws.onclose = () => {
    document.getElementById('connectionBadge').classList.add('disconnected');
    document.getElementById('connectionText').textContent = 'Відключено';
    setTimeout(connect, 3000);
  };

  ws.onerror = () => ws.close();

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);

    if (msg.type === 'log') addLogEntry(msg.data);
    else if (msg.type === 'pipeline') updatePipeline(msg.data);
    else if (msg.type === 'stats') updateStats(msg.data);
    else if (msg.type === 'request') updateLastRequest(msg.data);
    else if (msg.type === 'init') handleInit(msg.data);
  };
}

function handleInit(data) {
  clearLogs();
  if (data.logs) data.logs.forEach(l => addLogEntry(l, false));
  if (data.stats) updateStats(data.stats);
  if (data.pipeline) updatePipeline(data.pipeline);
  if (data.last_request && data.last_request.text) updateLastRequest(data.last_request);
}

function addLogEntry(log, animate = true) {
  const container = document.getElementById('logsContainer');
  const empty = container.querySelector('.empty-state');
  if (empty) empty.remove();

  const el = document.createElement('div');
  el.className = 'log-entry';
  el.dataset.level = log.level;
  if (!animate) el.style.animation = 'none';

  if (logFilter !== 'all' && log.level !== logFilter) {
    el.style.display = 'none';
  }

  el.innerHTML = `
    <span class="log-time">${log.timestamp}</span>
    <span class="log-level" style="color:${log.color}">${log.level}</span>
    <span class="log-source">${log.logger}</span>
    <span class="log-msg">${escapeHtml(log.message)}</span>
  `;

  container.appendChild(el);

  if (autoScroll) container.scrollTop = container.scrollHeight;

  // Keep max 500 entries in DOM
  while (container.children.length > 500) container.removeChild(container.firstChild);
}

function updatePipeline(pipeline) {
  const statusEl = document.getElementById('pipelineStatus');
  const statusMap = { idle:'Очікування', processing:'В процесі ⏳', done:'Завершено ✅', error:'Помилка ❌' };
  statusEl.textContent = statusMap[pipeline.status] || pipeline.status;

  Object.entries(pipeline.stages).forEach(([key, stage]) => {
    const el = document.getElementById(`stage-${key}`);
    if (!el) return;
    el.className = `stage ${stage.status === 'processing' ? 'active' : stage.status === 'done' ? 'done' : stage.status === 'error' ? 'error' : ''}`;
    const detail = document.getElementById(`detail-${key}`);
    if (stage.detail) detail.textContent = stage.detail;
    const progress = document.getElementById(`progress-${key}`);
    progress.style.width = `${stage.progress}%`;
  });
}

function updateStats(stats) {
  document.getElementById('statRequests').textContent = stats.total_requests || 0;
  document.getElementById('statSlides').textContent = stats.total_slides_generated || 0;
  document.getElementById('statUptime').textContent = stats.uptime || '00:00:00';
  document.getElementById('statErrors').textContent = stats.total_errors || 0;
}

function updateLastRequest(req) {
  document.getElementById('lastRequestText').textContent = req.text || '—';
  document.getElementById('lastRequestTitle').textContent = `📌 ${req.title || '—'}`;
  document.getElementById('lastRequestBlocks').textContent = `📊 ${req.blocks_count || 0} блоків`;
  document.getElementById('lastRequestTime').textContent = `🕐 ${req.timestamp || '—'}`;
}

function setLogFilter(filter, btn) {
  logFilter = filter;
  document.querySelectorAll('.log-btn[data-filter]').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');

  document.querySelectorAll('.log-entry').forEach(el => {
    el.style.display = (filter === 'all' || el.dataset.level === filter) ? '' : 'none';
  });
}

function clearLogs() {
  const container = document.getElementById('logsContainer');
  container.innerHTML = '<div class="empty-state"><div class="empty-state-icon">📋</div><div>Логи очищено</div></div>';
}

function escapeHtml(text) {
  const d = document.createElement('div');
  d.textContent = text;
  return d.innerHTML;
}

// Uptime counter
setInterval(() => {
  const el = document.getElementById('statUptime');
  const parts = el.textContent.split(':').map(Number);
  let secs = parts[0]*3600 + parts[1]*60 + parts[2] + 1;
  const h = String(Math.floor(secs/3600)).padStart(2,'0');
  const m = String(Math.floor((secs%3600)/60)).padStart(2,'0');
  const s = String(secs%60).padStart(2,'0');
  el.textContent = `${h}:${m}:${s}`;
}, 1000);

connect();
</script>
</body>
</html>"""


async def handle_index(request):
    return web.Response(text=DASHBOARD_HTML, content_type="text/html")


async def handle_ws(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    
    dashboard.websockets.append(ws)
    logger.info(f"Dashboard client connected ({len(dashboard.websockets)} total)")
    
    # Send initial state
    await ws.send_json({
        "type": "init",
        "data": {
            "logs": list(dashboard.logs),
            "stats": dashboard.get_stats(),
            "pipeline": dashboard.pipeline,
            "last_request": dashboard.last_request,
        },
    })
    
    try:
        async for msg in ws:
            pass  # Client doesn't send messages
    finally:
        dashboard.websockets.remove(ws)
        logger.info(f"Dashboard client disconnected ({len(dashboard.websockets)} total)")
    
    return ws


async def handle_api_stats(request):
    return web.json_response(dashboard.get_stats())


async def handle_api_pipeline(request):
    return web.json_response(dashboard.pipeline)


def create_dashboard_app() -> web.Application:
    """Create the aiohttp application for the dashboard."""
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_get("/ws", handle_ws)
    app.router.add_get("/api/stats", handle_api_stats)
    app.router.add_get("/api/pipeline", handle_api_pipeline)
    return app


async def start_dashboard(port: int = 8080) -> web.AppRunner:
    """Start the dashboard web server."""
    setup_dashboard_logging()
    
    app = create_dashboard_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    
    logger.info(f"📊 Dashboard running at http://localhost:{port}")
    return runner
