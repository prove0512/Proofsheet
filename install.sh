#!/usr/bin/env bash
# BurstCull 개발환경 설치 스크립트
# 사용법: 프로젝트 폴더에서  ./install.sh
set -euo pipefail

PY_FORMULA="python@3.12"
VENV_DIR=".venv"
cd "$(dirname "$0")"

echo "== BurstCull 개발환경 설치 =="

# 1) macOS / Homebrew 확인
if [[ "$(uname)" != "Darwin" ]]; then
  echo "macOS에서만 실행할 수 있어요." >&2; exit 1
fi
# Homebrew가 PATH에 없을 수 있으니 기본 위치부터 확인
for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
  [[ -x "$b" ]] && eval "$("$b" shellenv)" && break
done
if ! command -v brew >/dev/null 2>&1; then
  echo "→ Homebrew 설치 (Mac 로그인 비밀번호를 물어봐요. 입력해도 화면엔 안 보여요)"
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
    [[ -x "$b" ]] && eval "$("$b" shellenv)" && break
  done
  # 새 터미널에서도 brew가 잡히도록 ~/.zprofile에 등록 (중복 방지)
  line="eval \"\$($(command -v brew) shellenv)\""
  grep -qxF "$line" ~/.zprofile 2>/dev/null || echo "$line" >> ~/.zprofile
fi
echo "✓ $(brew --version | head -1)"

# 기존 .venv가 brew 파이썬이 아닌 다른 파이썬으로 만들어졌으면 알려주기
if [[ -x "$VENV_DIR/bin/python" ]] && ! "$VENV_DIR/bin/python" -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)'; then
  echo "! 기존 $VENV_DIR 은 $("$VENV_DIR/bin/python" --version) 으로 만들어졌어요. Python 3.12로 다시 만듭니다."
  rm -rf "$VENV_DIR"
fi

# 2) Python, ExifTool 설치 (이미 있으면 건너뜀)
for f in "$PY_FORMULA" exiftool; do
  if brew list --formula "$f" >/dev/null 2>&1; then
    echo "✓ $f 이미 설치됨"
  else
    echo "→ $f 설치 중..."
    brew install "$f"
  fi
done

PY_BIN="$(brew --prefix "$PY_FORMULA")/bin/python3.12"

# 3) 가상환경 생성 (프로젝트 폴더 안에만 패키지가 깔림)
if [[ ! -d "$VENV_DIR" ]]; then
  echo "→ 가상환경 생성: $VENV_DIR"
  "$PY_BIN" -m venv "$VENV_DIR"
fi

# 4) 파이썬 패키지 설치
"$VENV_DIR/bin/python" -m pip install --upgrade pip --quiet
"$VENV_DIR/bin/python" -m pip install -r requirements.txt

# 5) 확인
echo
echo "== 설치 확인 =="
"$VENV_DIR/bin/python" --version
echo "ExifTool $(exiftool -ver)"
"$VENV_DIR/bin/python" -c "import PySide6; print('PySide6', PySide6.__version__)"

# 6) 프로젝트 기본 폴더
mkdir -p core ui scripts tests

echo
echo "완료! 작업 시작 전엔:  source $VENV_DIR/bin/activate"
