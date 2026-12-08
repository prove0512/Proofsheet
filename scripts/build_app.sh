#!/usr/bin/env bash
# Proofsheet.app 만들기 — Mac에서 실행.
#   ./scripts/build_app.sh
# 결과: ~/Applications/Proofsheet.app  (독에 끌어다 두고 쓰면 됨)
# 코드를 고친 뒤에는 다시 실행해야 앱에 반영된다. 개발 중엔 python app.py 로 바로 실행.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -x .venv/bin/python ]]; then
  echo "먼저 ./install.sh 를 실행해 주세요." >&2; exit 1
fi

echo "→ PyInstaller 준비"
.venv/bin/python -m pip install --quiet "pyinstaller>=6.10"

echo "→ 앱 빌드 (1~2분)"
rm -rf build dist
.venv/bin/python -m PyInstaller --noconfirm --log-level WARN Proofsheet.spec

DEST="$HOME/Applications"
mkdir -p "$DEST"
rm -rf "$DEST/Proofsheet.app"
cp -R dist/Proofsheet.app "$DEST/"
rm -rf build dist

echo
echo "완료: $DEST/Proofsheet.app ($(du -sh "$DEST/Proofsheet.app" | cut -f1))"
echo "Finder에서 열거나 독에 끌어다 두세요. 폴더를 앱 아이콘에 끌어다 놓아도 열려요."
open -R "$DEST/Proofsheet.app" 2>/dev/null || true
