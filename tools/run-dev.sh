#!/usr/bin/env bash
# 开发模式启动脚本：backend (uvicorn --reload) + frontend (vite dev)
#
# 用法：
#   tools/run-dev.sh start            起动 backend + frontend，PID/log 写 .run/
#   tools/run-dev.sh stop             停止两端（含子进程）
#   tools/run-dev.sh restart          重启
#   tools/run-dev.sh status           查看运行状态
#   tools/run-dev.sh logs [be|fe]     tail 日志（默认 be）

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="$ROOT/.run"
PID_BE="$RUN_DIR/backend.pid"
PID_FE="$RUN_DIR/frontend.pid"
LOG_BE="$RUN_DIR/backend.log"
LOG_FE="$RUN_DIR/frontend.log"

mkdir -p "$RUN_DIR"

is_running() {
  local pid_file="$1"
  [[ -f "$pid_file" ]] && kill -0 "$(cat "$pid_file" 2>/dev/null)" 2>/dev/null
}

have_setsid() { command -v setsid >/dev/null 2>&1; }

start_backend() {
  if is_running "$PID_BE"; then
    echo "backend already running (pid $(cat "$PID_BE"))"
    return
  fi
  cd "$ROOT/backend"
  local py
  if [[ -x "$ROOT/backend/.venv/bin/python" ]]; then
    py="$ROOT/backend/.venv/bin/python"
  else
    py="$(command -v python3 || command -v python)"
    if [[ -z "$py" ]]; then
      echo "ERROR: python not found and backend/.venv missing" >&2
      exit 1
    fi
  fi
  local cmd=("$py" -m uvicorn paper_splitter.main:create_app
    --factory --host 127.0.0.1 --port 4100 --reload
    --reload-dir paper_splitter)
  if have_setsid; then
    setsid "${cmd[@]}" > "$LOG_BE" 2>&1 < /dev/null &
  else
    nohup "${cmd[@]}" > "$LOG_BE" 2>&1 < /dev/null &
  fi
  echo $! > "$PID_BE"
  echo "backend started (pid $(cat "$PID_BE"), log: $LOG_BE, python: $py)"
}

start_frontend() {
  if is_running "$PID_FE"; then
    echo "frontend already running (pid $(cat "$PID_FE"))"
    return
  fi
  cd "$ROOT/frontend"
  if have_setsid; then
    setsid npm run dev > "$LOG_FE" 2>&1 < /dev/null &
  else
    nohup npm run dev > "$LOG_FE" 2>&1 < /dev/null &
  fi
  echo $! > "$PID_FE"
  echo "frontend started (pid $(cat "$PID_FE"), log: $LOG_FE)"
}

stop_one() {
  local pid_file="$1"
  local name="$2"
  if [[ ! -f "$pid_file" ]]; then
    echo "$name not running"
    return
  fi
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if [[ -z "$pid" ]]; then
    rm -f "$pid_file"
    echo "$name not running"
    return
  fi
  # 用 setsid 起的：pid 即 pgid，发负号到整个 process group 一次杀光所有子孙
  if have_setsid; then
    kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
  else
    pkill -P "$pid" 2>/dev/null || true
    kill -TERM "$pid" 2>/dev/null || true
  fi
  # 等待退出，最多 3s
  for _ in 1 2 3 4 5 6; do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.5
  done
  if have_setsid; then
    kill -KILL -- "-$pid" 2>/dev/null || true
  else
    kill -KILL "$pid" 2>/dev/null || true
  fi
  rm -f "$pid_file"
  echo "$name stopped"
}

status_one() {
  local pid_file="$1"
  local name="$2"
  if is_running "$pid_file"; then
    echo "$name: running (pid $(cat "$pid_file"))"
  else
    echo "$name: stopped"
  fi
}

case "${1:-start}" in
  start)
    start_backend
    start_frontend
    echo ""
    echo "Backend:  http://127.0.0.1:4100"
    echo "Frontend: http://127.0.0.1:5173"
    ;;
  stop)
    stop_one "$PID_FE" "frontend"
    stop_one "$PID_BE" "backend"
    ;;
  restart)
    "$0" stop
    "$0" start
    ;;
  status)
    status_one "$PID_BE" "backend"
    status_one "$PID_FE" "frontend"
    ;;
  logs)
    target="${2:-be}"
    case "$target" in
      be|backend) tail -f "$LOG_BE" ;;
      fe|frontend) tail -f "$LOG_FE" ;;
      *) echo "usage: $0 logs [be|fe]"; exit 2 ;;
    esac
    ;;
  *)
    echo "usage: $0 {start|stop|restart|status|logs [be|fe]}"
    exit 2
    ;;
esac
