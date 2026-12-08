#!/usr/bin/env bash
# BurstCull 실행 (가상환경을 켤 필요 없이)
#   ./run.sh                 시작 화면
#   ./run.sh 사진폴더         그 폴더로 바로 셀렉
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  echo "가상환경이 없어요. 먼저 ./install.sh 를 실행해 주세요." >&2
  exit 1
fi
exec .venv/bin/python app.py "$@"
