"""앱이 SSD(맥 내장 디스크)에 쓰는 위치들을 한 곳에.

  macOS:
    설정·작업 DB : ~/Library/Application Support/BurstCull/
    프록시 캐시   : ~/Library/Caches/BurstCull/        (지워도 다시 만들 수 있는 것만)
  Windows:
    설정·작업 DB : %APPDATA%\\BurstCull\\
    프록시 캐시   : %LOCALAPPDATA%\\BurstCull\\Cache\\
  환경변수 BURSTCULL_HOME 을 주면 그 아래 support/, cache/ 를 쓴다 (테스트용).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _home_override() -> Path | None:
    env = os.environ.get("BURSTCULL_HOME")
    return Path(env).expanduser() if env else None


def support_dir() -> Path:
    if (h := _home_override()):
        return h / "support"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "BurstCull"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "BurstCull"
    return Path.home() / ".local" / "share" / "burstcull"


def cache_dir() -> Path:
    if (h := _home_override()):
        return h / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "BurstCull"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "BurstCull" / "Cache"
    return Path.home() / ".cache" / "burstcull"


def libraries_dir() -> Path:
    """폴더별 작업 DB (SSD 쪽 사본)."""
    return support_dir() / "libraries"
