"""앱이 SSD(맥 내장 디스크)에 쓰는 위치들을 한 곳에.

  macOS:
    설정·작업 DB : ~/Library/Application Support/Proofsheet/
    프록시 캐시   : ~/Library/Caches/Proofsheet/        (지워도 다시 만들 수 있는 것만)
  Windows:
    설정·작업 DB : %APPDATA%\\Proofsheet\\
    프록시 캐시   : %LOCALAPPDATA%\\Proofsheet\\Cache\\
  환경변수 BURSTCULL_HOME 을 주면 그 아래 support/, cache/ 를 쓴다 (테스트용).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _home_override() -> Path | None:
    env = os.environ.get("BURSTCULL_HOME")
    return Path(env).expanduser() if env else None


def _adopt(new: Path, old: Path) -> Path:
    """예전 이름(BurstCull) 폴더가 있으면 새 이름으로 옮겨서 설정·캐시를 이어 쓴다."""
    if not new.exists() and old.exists():
        try:
            new.parent.mkdir(parents=True, exist_ok=True)
            old.rename(new)
        except OSError:
            pass
    return new


def support_dir() -> Path:
    if (h := _home_override()):
        return h / "support"
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
        return _adopt(base / "Proofsheet", base / "BurstCull")
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Proofsheet"
    return Path.home() / ".local" / "share" / "proofsheet"


def cache_dir() -> Path:
    if (h := _home_override()):
        return h / "cache"
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
        return _adopt(base / "Proofsheet", base / "BurstCull")
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Proofsheet" / "Cache"
    return Path.home() / ".cache" / "proofsheet"


def libraries_dir() -> Path:
    """폴더별 작업 DB (SSD 쪽 사본)."""
    return support_dir() / "libraries"
