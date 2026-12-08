#!/usr/bin/env bash
# BurstCull 개발환경 제거 스크립트
# 기본: 프로젝트의 가상환경(.venv)만 삭제. 코드와 사진은 건드리지 않음.
# 옵션: ./uninstall.sh --all  → brew로 깐 python@3.12, exiftool도 제거
set -euo pipefail

cd "$(dirname "$0")"

if [[ -d .venv ]]; then
  rm -rf .venv
  echo "✓ 가상환경(.venv) 삭제"
else
  echo "가상환경이 없어요 (이미 삭제됨)"
fi
find . -name "__pycache__" -type d -prune -exec rm -rf {} +

if [[ "${1:-}" == "--all" ]]; then
  echo
  echo "python@3.12, exiftool 을 Homebrew에서 제거합니다."
  echo "(다른 프로그램이 이 python을 쓰고 있다면 영향이 있을 수 있어요)"
  read -r -p "계속할까요? [y/N] " ans
  if [[ "$ans" =~ ^[Yy]$ ]]; then
    brew uninstall --ignore-dependencies exiftool python@3.12 || true
    echo "✓ Homebrew 패키지 제거"
  else
    echo "Homebrew 패키지는 남겨둠"
  fi
fi

echo "완료"
echo "(Homebrew 자체까지 지우려면: https://github.com/Homebrew/install 의 uninstall.sh 사용)"
