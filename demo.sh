#!/usr/bin/env bash
# 시연용 한 번에 켜기: 실시간 분석 로컬 서버 + 웹 개발 서버를 켜고 점검 시작 화면을 엽니다.
#   ./demo.sh            (레포 루트에서)
# Ctrl+C 한 번에 둘 다 종료합니다. 로그: data/live/demo-server.log, data/live/demo-web.log
set -u
cd "$(dirname "$0")"
ROOT="$(pwd)"
PY="$ROOT/.venv/bin/python"
OCR_PY="${MIX_OCR_PYTHON:-$HOME/.venvs/mix-ocr/bin/python}"
SERVER_PORT=8765
WEB_PORT=5173
URL="http://localhost:$WEB_PORT/#/"
LOG_DIR="$ROOT/data/live"

# ---------- 켜기 전 확인 (문제마다 한 줄) ----------
problems=()
[ -x "$PY" ] || problems+=("레포 파이썬 환경이 없습니다: .venv/bin/python")
if [ ! -x "$OCR_PY" ]; then
  problems+=("OCR 환경이 없습니다: $OCR_PY (MIX_OCR_PYTHON으로 지정하거나 scripts/README.md의 실시간 분석 준비를 따르세요)")
elif ! "$OCR_PY" -c 'import importlib.util as u, sys; sys.exit(0 if u.find_spec("paddleocr") else 1)' 2>/dev/null; then
  problems+=("OCR 환경에 paddleocr가 없습니다: $OCR_PY (requirements.txt를 설치하세요)")
fi
# 키는 있는지만 확인하고 값은 읽어서 출력하지 않음
if [ -z "${OPENAI_API_KEY:-}" ] && ! grep -Eq '^[[:space:]]*OPENAI_API_KEY[[:space:]]*=[[:space:]]*[^[:space:]"'"'"']' rag/.env 2>/dev/null; then
  problems+=("OpenAI 키가 없습니다: rag/.env에 OPENAI_API_KEY를 넣으세요")
fi
[ -d web/node_modules ] || problems+=("웹 패키지가 없습니다: cd web && npm install")
[ -f web/public/data/processed/report/index.json ] || problems+=("리포트 데이터가 없습니다: 먼저 .venv/bin/python scripts/run_pipeline.py를 실행하세요")
command -v npm >/dev/null || problems+=("npm이 없습니다: Node.js를 설치하세요")
for p in $SERVER_PORT $WEB_PORT; do
  lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1 && problems+=("포트 $p를 이미 다른 프로그램이 쓰고 있습니다 (lsof -iTCP:$p로 확인 후 종료하세요)")
done
if [ ${#problems[@]} -gt 0 ]; then
  echo "시작할 수 없습니다:"
  printf '  - %s\n' "${problems[@]}"
  exit 1
fi

# ---------- 켜기 ----------
mkdir -p "$LOG_DIR"
pids=()
cleanup() {
  local rc=$1
  trap - INT TERM EXIT
  echo
  echo "종료하는 중..."
  for pid in ${pids[@]+"${pids[@]}"}; do kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null; done
  for pid in ${pids[@]+"${pids[@]}"}; do wait "$pid" 2>/dev/null; done
  echo "로컬 분석 서버와 웹 개발 서버를 종료했습니다."
  exit "$rc"
}
trap 'cleanup 0' INT TERM
trap 'cleanup $?' EXIT

# 두 서버만 각자 프로세스 그룹으로 띄움(set -m) → 종료할 때 npm이 띄운 vite까지 그룹째 끔.
# 그 뒤 set +m: 대기 중인 sleep 등이 터미널 앞 그룹을 가져가 Ctrl+C를 대신 받지 않게.
set -m
echo "로컬 분석 서버 켜는 중 (포트 $SERVER_PORT)"
"$PY" scripts/live_server.py --port $SERVER_PORT >"$LOG_DIR/demo-server.log" 2>&1 &
pids+=($!)
echo "웹 개발 서버 켜는 중 (포트 $WEB_PORT)"
(cd web && exec npm run dev -- --port $WEB_PORT --strictPort) >"$LOG_DIR/demo-web.log" 2>&1 &
pids+=($!)
set +m

ready() { curl -s -o /dev/null --max-time 1 "$1"; }
for i in $(seq 1 60); do
  s=0; w=0
  ready "http://127.0.0.1:$SERVER_PORT/api/health" && s=1
  ready "http://localhost:$WEB_PORT/" && w=1
  [ $s = 1 ] && [ $w = 1 ] && break
  for pid in ${pids[@]+"${pids[@]}"}; do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "서버가 켜지다 멈췄습니다. 로그:"
      tail -n 15 "$LOG_DIR/demo-server.log" "$LOG_DIR/demo-web.log"
      exit 1
    fi
  done
  sleep 0.5
done
if [ $s != 1 ] || [ $w != 1 ]; then
  echo "30초 안에 준비되지 않았습니다 (분석 서버 $s · 웹 $w). 로그: $LOG_DIR/demo-*.log"
  exit 1
fi

echo "준비 완료: 분석 서버 http://127.0.0.1:$SERVER_PORT · 웹 $URL"
open "$URL" 2>/dev/null || echo "브라우저를 열지 못했습니다. 직접 여세요: $URL"
echo "Ctrl+C를 누르면 둘 다 종료합니다."
while true; do
  for pid in ${pids[@]+"${pids[@]}"}; do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "서버 하나가 종료됐습니다. 로그: $LOG_DIR/demo-*.log"
      exit 1
    fi
  done
  sleep 1
done
