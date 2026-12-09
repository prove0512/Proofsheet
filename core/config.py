"""앱 전체 설정 (폴더마다가 아니라 사용자 한 명 기준).

빠른 태그 목록, 자동 넘김 같은 취향 설정을 JSON 파일 하나에 저장한다.
  macOS : ~/Library/Application Support/Proofsheet/config.json
  환경변수 BURSTCULL_CONFIG 로 바꿀 수 있음
PC를 리셋해도 사진 폴더의 셀렉 결과(proofsheet.db)는 안전하고, 여기엔 취향만 있다.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from core.paths import support_dir


def config_path() -> Path:
    env = os.environ.get("BURSTCULL_CONFIG")
    if env:
        return Path(env).expanduser()
    return support_dir() / "config.json"


@dataclass
class Config:
    quick_tags: list[str] = field(default_factory=list)   # Shift+1~9 에 대응
    language: str = "auto"          # 'auto' / 'ko' / 'en'
    sound: bool = False             # Pass/Fail 효과음
    write_meta: bool = True         # 별점·태그를 사진 파일(XMP)에도 바로 씀 → 라이트룸에서 보임
    show_clipping: bool = False     # 명부·암부 클리핑 표시 (⇧X, 히스토그램 클릭)
    advance_after_mark: bool = False  # Pass/Fail 후 자동으로 다음 사진 (` 키로 켜고 끔)
    show_tagbar: bool = True        # B 키로 토글
    show_guide: bool = True         # I 키로 토글 (왼쪽 위 키 가이드)
    show_info: bool = True          # Y 키로 토글 (오른쪽 위 메타데이터 패널)
    keep_zoom_in_group: bool = True  # 같은 그룹 안에서 넘길 때 확대 위치 유지
    cache_limit_gb: float = 10.0    # 프록시 캐시 최대 용량
    recent_folders: list[str] = field(default_factory=list)   # 시작 화면 '최근' 목록
    done_folders: list[str] = field(default_factory=list)     # ⚑ 셀렉 완료로 표시한 폴더
    browser_root: str = ""          # 폴더 탭 트리가 보여주던 위치
    browser_folder: str = ""        # 마지막으로 고른 폴더
    scope_color: bool = True        # 스코프 컬러/흑백 (스코프 구석 버튼)
    scope_gain: float = 1.5         # 스코프 밝기 (스코프 구석 −/+ 버튼)
    window_state: str = ""          # 셀렉 창의 스코프 패널 위치 (Qt saveState, base64)
    window_geometry: str = ""
    import_root: str = ""           # 카드에서 가져올 때 날짜 폴더를 만들 곳 (하드디스크)
    folder_format: str = "%y-%m-%d"  # 날짜 폴더 이름 (26-12-01)
    day_start_hour: int = 4         # 이 시각 전에 찍은 사진은 전날 폴더로 (밤샘 촬영)

    MAX_QUICK_TAGS = 9

    @classmethod
    def load(cls) -> "Config":
        path = config_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def save(self) -> None:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    def add_quick_tag(self, name: str) -> bool:
        """빠른 태그에 추가. 이미 있거나 꽉 찼으면 False."""
        if name in self.quick_tags or len(self.quick_tags) >= self.MAX_QUICK_TAGS:
            return False
        self.quick_tags.append(name)
        return True

    def add_recent(self, folder: str, limit: int = 12) -> None:
        if folder in self.recent_folders:
            self.recent_folders.remove(folder)
        self.recent_folders.insert(0, folder)
        del self.recent_folders[limit:]

    def remove_quick_tag(self, name: str) -> None:
        if name in self.quick_tags:
            self.quick_tags.remove(name)
