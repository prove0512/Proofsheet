"""화면 글자 한국어/영어 전환.

    tr("사진 {n}장", n=5)  →  한국어: '사진 5장'   영어: '5 photos'

- 원문(한국어)이 곧 열쇠. 영어 사전에 없으면 한국어 그대로 나온다.
- 언어는 설정의 language: 'auto'(시스템 언어), 'ko', 'en'.
- {cmd}·{alt} 는 Mac이면 ⌘·⌥, Windows면 Ctrl·Alt 로 바뀐다.
"""
from __future__ import annotations

import sys

LANG = "ko"
CMD = "⌘" if sys.platform == "darwin" else "Ctrl+"
ALT = "⌥" if sys.platform == "darwin" else "Alt+"


def setup(choice: str) -> str:
    """설정값('auto'/'ko'/'en')으로 언어를 정한다."""
    global LANG
    if choice in ("ko", "en"):
        LANG = choice
    else:
        from PySide6.QtCore import QLocale
        LANG = "ko" if QLocale.system().language() == QLocale.Korean else "en"
    return LANG


def tr(text: str, **kw) -> str:
    s = EN.get(text, text) if LANG == "en" else text
    kw.setdefault("cmd", CMD)
    kw.setdefault("alt", ALT)
    try:
        return s.format(**kw)
    except (KeyError, IndexError, ValueError):
        return s


EN: dict[str, str] = {
    # ---- 공통 / 탭 ----
    "폴더": "Folders",
    "셀렉 — {name}": "Cull — {name}",
    "저장하고 닫기 ({cmd}W)": "Save and close ({cmd}W)",
    "취소": "Cancel",
    "이미지를 불러오는 중…": "Loading image…",
    "Burst {n:02d} · {count}장": "Burst {n:02d} · {count} photos",
    # ---- 스코프 ----
    "히스토그램  X": "Histogram  X",
    "벡터스코프  V": "Vectorscope  V",
    "웨이브폼  T": "Waveform  T",
    "모든 스코프를 컬러/흑백으로": "Switch all scopes between color and mono",
    "스코프를 어둡게": "Dim scopes",
    "스코프를 밝게": "Brighten scopes",
    "컬러": "Color",
    "흑백": "Mono",
    "암부": "Shadows",
    "명부": "Highlights",
    # ---- 태그 ----
    "빠른 태그": "Quick tags",
    "⇧숫자 붙이기·떼기   Enter 새 태그   {alt}Enter 빠른 태그로 등록":
        "⇧+number toggle   Enter new tag   {alt}Enter save as quick tag",
    "Enter로 태그를 입력하고 {alt}Enter로 등록하면 여기에 생겨요":
        "Type a tag with Enter, press {alt}Enter to keep it here",
    "'{name}' 빠른 태그에서 빼기": "Remove '{name}' from quick tags",
    "태그 — {target}": "Tag — {target}",
    "태그 이름": "Tag name",
    "Enter: 이 사진 · Shift+Enter: 그룹 전체 · {alt}Enter: 빠른 태그로 등록 · Esc: 취소":
        "Enter: this photo · Shift+Enter: whole burst · {alt}Enter: save as quick tag · Esc: cancel",
    # ---- 가져오기 창 ----
    "월화수목금토일": "MonTueWedThuFriSatSun",
    "날짜": "Date", "폴더 이름 (더블클릭해서 고치기)": "Folder name (double-click to edit)",
    "사진": "Photos", "복사할 파일": "To copy", "이미 있음": "Already there", "이름 바뀜": "Renamed",
    "카드에서 가져오기": "Import from card",
    "가져올 사진: <b>{src}</b> &nbsp; ({n}장)": "Importing from: <b>{src}</b> &nbsp; ({n} photos)",
    "바꾸기": "Change",
    "새벽 {h}시 전에 찍은 사진은 전날 폴더로 들어가요 · 카드의 원본은 지우지 않아요 · 이미 가져온 사진은 건너뛰어요":
        "Photos taken before {h} AM go to the previous day · Originals on the card are never deleted · "
        "Already imported photos are skipped",
    "가져오기": "Import",
    "가져갈 곳: <b>{dest}</b>": "Import to: <b>{dest}</b>",
    "<b>복사할 파일 {n}개 · {gb:.1f}GB</b>": "<b>{n} files to copy · {gb:.1f} GB</b>",
    " — 전부 이미 가져온 사진이에요": " — everything is already imported",
    "가져갈 곳 (하드디스크의 사진 폴더)": "Import to (photo folder on your drive)",
    # ---- 셀렉 화면 ----
    "닫기": "Close",
    "나머지 {n}장 Fail → 다음 그룹": "Rest {n} → Fail, next burst",
    "다음 그룹": "Next burst",
    "되돌림": "Undone",
    "되돌릴 게 없어요": "Nothing to undo",
    "Pass/Fail 후 다음 사진으로 넘어감": "Move to next photo after Pass/Fail",
    "Pass/Fail 후 이 사진에 머묾": "Stay on photo after Pass/Fail",
    "사진이 없어요": "No photos",
    "{name}: 미리보기 만드는 중…": "{name}: building preview…",
    "단독 사진": "Single photo",
    "스코프 밝기 {i}/{n}": "Scope brightness {i}/{n}",
    "자동 넘김 켬 →   (`)": "Auto-advance on →   (`)",
    "자동 넘김 끔   (`)": "Auto-advance off   (`)",
    "단독": "Single", "미정": "Undecided",
    "촬영": "Shot", "시각": "Time", "모드": "Mode", "보정": "Comp.", "측광": "Metering",
    "렌즈": "Lens", "초점거리": "Focal length", "거리": "Distance", "색": "Color",
    "색공간": "Color space", "픽처 컨트롤": "Picture Control", "D-라이팅": "D-Lighting",
    "파일": "File", "크기": "Size", "카메라": "Camera", "플래시": "Flash",
    "맞춤": "Fit", "시각 없음": "No time",
    "  그룹 {g}/{gs}  ·  {i}/{n}장": "  Burst {g}/{gs}  ·  {i}/{n}",
    "   │   캐시 {c}/{n}": "   │   Cache {c}/{n}",
    "끝난 그룹 {d}/{n}": "Bursts done {d}/{n}",
    "붙임": "added", "뗌": "removed",
    "{name} (그룹 {n}장)": "{name} (burst of {n})",
    "#{name} → 그룹 {n}장": "#{name} → {n} photos in burst",
    " · 빠른 태그 {n}번에 등록": " · saved as quick tag {n}",
    " · 빠른 태그는 이미 있거나 9개가 꽉 찼어요": " · already a quick tag, or all 9 are used",
    # ---- 폴더 화면 ----
    "홈": "Home", "데스크탑": "Desktop", "캐시 비우기": "Clear cache", "위치": "Locations", "최근": "Recent",
    "폴더를 고르세요": "Choose a folder",
    "가운데에서 사진 폴더를 고르거나, 폴더를 이 창에 끌어다 놓으세요.":
        "Pick a photo folder in the middle, or drop a folder onto this window.",
    "셀렉 시작": "Start culling", "스캔해서 DB 만들기": "Scan and build database",
    "프록시를 SSD에 미리 만들기": "Pre-build previews on SSD", "RAW에서 JPEG 꺼내기": "Extract JPEGs from RAW",
    " 초": " s", "다시 묶기": "Regroup", "자동": "Auto",
    "촬영 간격 분포를 보고 연사 안의 간격과 장면 사이 간격의 경계를 자동으로 찾아요":
        "Finds the boundary between gaps inside a burst and gaps between scenes from the timing of your shots",
    "Pass/Fail 폴더로 정리": "Sort into Pass/Fail folders", "정리 되돌리기": "Undo sorting",
    "셀렉 마무리 — Fail 삭제, 미정은 JPEG만": "Finish — delete Fail, keep only JPEG of undecided",
    "준비": "Prepare", "연사로 볼 간격": "Burst gap", "마무리": "Finish",
    "대표 사진은 셀렉을 시작하면 생겨요": "A cover photo appears once you start culling",
    "셀렉": "Culling", "연사": "Bursts", "표시": "Marked", "SSD 캐시": "SSD cache", "정리": "Sorted",
    "RAW / JPEG 폴더로 정리됨": "Sorted into RAW / JPEG folders",
    "EXIF 읽기": "Reading EXIF", "스캔": "Scan", "작은 미리보기": "Small previews", "원본 크기": "Full size",
    "프록시 만들기": "Build previews", "JPEG 꺼내기": "Extract JPEGs",
    "옮길 파일이 없어요. 이미 그 상태예요.": "Nothing to move — already in that state.",
    "셀렉 마무리": "Finish culling", "Pass 사진의 JPEG도 지우기 (RAW만 남김)": "Also delete JPEGs of Pass photos (keep RAW only)",
    "휴지통으로 보내기": "Move to Trash", "휴지통으로": "Moving to Trash",
    "가져올 카드(또는 폴더)": "Card (or folder) to import from",
    "가져갈 곳 — 날짜 폴더들을 만들 하드디스크 폴더": "Destination — drive folder where date folders are created",
    "촬영 정보 읽기": "Reading shot info", "카드 읽기": "Reading card", "MB 복사": "MB copied",
    "지금은 찾을 수 없어요 — 외장하드가 빠졌을 수 있어요": "Not found — the external drive may be disconnected",
    "지금은 찾을 수 없어요. 외장하드를 연결하면 이어서 작업할 수 있어요.":
        "Not found. Connect the external drive to continue.",
    "RAW {n}장": "RAW {n}", ", JPG {n}장": ", JPG {n}", "JPG {n}장": "JPG {n}",
    "별점 {n}장": "{n} rated", "태그 {n}종": "{n} tags",
    "아직 스캔하지 않았어요. 셀렉 시작을 누르면 먼저 스캔해요.": "Not scanned yet. Start culling scans it first.",
    "이 폴더엔 사진이 없어요. 날짜 폴더를 골라 주세요.": "No photos in this folder. Choose a date folder.",
    "SSD 캐시 {a:.1f} / {b:.0f}GB": "SSD cache {a:.1f} / {b:.0f} GB",
    "사진 약 {n}장 분량의 미리보기": "Previews for about {n} photos",
    "{t} 완료": "{t} done", "{t} 실패: {m}": "{t} failed: {m}",
    "사진 {t}장, 새로 {n} · 변경 {u}": "{t} photos, {n} new · {u} changed",
    "취소함 (새로 {n}개)": "Cancelled ({n} new)", "새로 만든 프록시 {n}개": "{n} new previews",
    "JPEG {n}장": "{n} JPEGs", ", 실패 {n}장": ", {n} failed",
    "{s}초": "{s} s", " (자동)": " (auto)", " — 연사 {n}개": " — {n} bursts",
    "(폴더 바로 아래)": "(folder root)", "결과 정리": "Sort results",
    "파일 {n}개를 옮길까요?": "Move {n} files?",
    "같은 폴더 안에서 이동만 하고, 지우거나 덮어쓰지 않아요.": "Files only move inside this folder; nothing is deleted or overwritten.",
    "옮김 {n}개": "{n} moved", ", 건너뜀 {n}개": ", {n} skipped",
    "✓ Pass {n}장</b> — RAW 보관": "✓ Pass {n}</b> — keep RAW",
    " (JPEG는 삭제)": " (delete JPEG)", " (JPEG도 보관)": " (keep JPEG too)",
    "✗ Fail {n}장</b> — RAW·JPEG 삭제": "✗ Fail {n}</b> — delete RAW and JPEG",
    "· 미정 {n}장</b> — JPEG만 남기고 RAW 삭제": "· Undecided {n}</b> — keep JPEG, delete RAW",
    "(JPEG가 없는 {n}장은 RAW 안의 JPEG를 먼저 꺼내 저장)": "({n} without a JPEG get one extracted from the RAW first)",
    "휴지통으로 보낼 파일 <b>{n}개 · {gb:.1f}GB</b>": "Files to move to Trash: <b>{n} · {gb:.1f} GB</b>",
    "휴지통을 비우기 전까지는 되살릴 수 있어요. 용량은 휴지통을 비울 때 확보돼요.":
        "You can restore them until you empty the Trash. Space is freed when you empty it.",
    "⚠ 아직 미정인 사진이 {n}장 있어요. 미정도 RAW가 지워져요.": "⚠ {n} photos are still undecided. Their RAW files will be deleted too.",
    "휴지통으로 {n}개 ({gb:.1f}GB)": "{n} moved to Trash ({gb:.1f} GB)",
    ", 확인 필요 {n}건: {p}": ", {n} need checking: {p}",
    "SSD 프록시 캐시를 전부 지울까요?\n(사진 원본과 셀렉 결과는 그대로이고, 캐시는 다시 만들 수 있어요)":
        "Clear the whole SSD preview cache?\n(Your photos and culling results stay; previews can be rebuilt)",
    "{src} 에서 사진을 찾지 못했어요.": "No photos found in {src}.",
    "{n}개 복사": "{n} copied", ", 문제 {n}건: {p}": ", {n} problems: {p}",
    "언어": "Language", "자동 (시스템)": "Auto (system)",
    "언어는 다시 열면 바뀌어요.": "Language changes after restarting Proofsheet.",
    "{n}개 그룹": "{n} groups",
    # ---- 셀렉 화면 (추가) ----
    "↺ 그룹 처음으로": "↺ Back to first in burst", "↻ 그룹 끝으로": "↻ To last in burst",
    "그룹 끝 — G로 마무리": "End of burst — press G to finish",
    "비교할 Pass 사진이 아직 없어요": "No Pass photo to compare with yet",
    "기준": "Reference", "AF 위치 정보가 없어 가운데를 확대해요": "No AF position recorded — zooming to the center",
    "복사하지 못했어요": "Couldn't copy",
    "클립보드에 복사 ({w}×{h})": "Copied to clipboard ({w}×{h})",
    "클리핑 표시 (JPEG 기준) · 빨강 {a:.1f}% · 파랑 {b:.1f}%": "Clipping (JPEG) · red {a:.1f}% · blue {b:.1f}%",
    "◆ 가장 선명": "◆ Sharpest", "선명": "Sharp", "흐림": "Soft", "흔들림?": "Shake?",
    "사진 (그룹 안에서 돎)": "Photo (cycles in burst)", "그룹": "Burst", "Pass / Fail": "Pass / Fail",
    "나머지 → Fail, 다음 그룹": "Rest → Fail, next burst", "별점": "Rating",
    "100% (마우스 위치)": "100% (at mouse)", "AF 지점 100%": "100% at AF point", "축소·확대": "Zoom out·in",
    "그리드": "Grid", "태그": "Tag", "되돌리기": "Undo", "{cmd}C": "{cmd}C", "JPEG 복사": "Copy JPEG",
    "A/B 비교": "A/B compare", "자동 넘김": "Auto-advance", "히스토그램": "Histogram",
    "클리핑 표시": "Clipping", "벡터스코프": "Vectorscope", "웨이브폼": "Waveform", "정보 패널": "Info panel",
    "태그 바": "Tag bar", "효과음": "Sounds", "도움말": "Help",
    "I  키·설정 ▸": "I  Keys·settings ▸", "I 접기 ◂": "I hide ◂",
    "생존 {p:.0f}%": "Kept {p:.0f}%", " · 마무리하면 {gb:.1f}GB 확보": " · finishing frees {gb:.1f} GB",
    "누르면 사진 위에 날아간 곳(빨강)·뭉개진 곳(파랑) 표시  ⇧X":
        "Click to show blown highlights (red) and crushed shadows (blue) on the photo  ⇧X",
    # ---- 폴더 화면 (추가) ----
    "생존률": "Kept", "마무리하면": "If finished",
    "{a:.1f}GB 중 {b:.1f}GB 확보": "frees {b:.1f} of {a:.1f} GB",
    "디스크 여유 {a:.0f} → {b:.0f}GB": "disk free {a:.0f} → {b:.0f} GB",
    "선명도": "Sharpness", "정보  Y": "Info  Y",
    "사진 파일에 별점을 쓰지 못했어요 (읽기 전용?)": "Couldn't write ratings into the photo files (read-only?)",
    "별점·태그를 사진 파일에도 써요 (라이트룸에서 보임)": "Ratings and tags are written into the photo files (visible in Lightroom)",
    "별점·태그를 Proofsheet에만 저장해요": "Ratings and tags are kept in Proofsheet only",
    "파일에 별점·태그": "Write to files",
    "예전 별점·태그 {n}장을 사진 파일에 쓰는 중…": "Writing earlier ratings and tags of {n} photos into the files…",
    "별점·태그 {n}장을 사진 파일에 썼어요 — 라이트룸에서 보여요": "Wrote ratings and tags of {n} photos into the files — Lightroom can see them",
    "용량": "Size", "디스크 여유 {free}": "{free} free on disk",
    "폴더 기준": "vs. folder",
    "#{name} 그룹에서 뗌 ({n}장)": "#{name} removed from burst ({n})",
    "이어서 셀렉 · {name}": "Resuming at {name}",
    "⇧숫자 이 사진   {alt}숫자 그룹 전체   Enter 새 태그   {alt}Enter 빠른 태그로 등록":
        "⇧+number this photo   {alt}number whole burst   Enter new tag   {alt}Enter save as quick tag",
    "Finder에서 열기": "Show in Finder", "탐색기에서 열기": "Show in Explorer",
    "셀렉 완료": "Culled", "셀렉할 것 {s}": "{s} left to cull",
    "⚑ 셀렉 완료로 표시": "⚑ Mark as culled", "셀렉 완료 표시 해제": "Unmark culled",
    " + 영상 {n}": " + {n} videos",
    "★1": "★1", "★2": "★2", "★3": "★3", "★4": "★4", "★5": "★5", "별점 지움": "No stars",
    "축소": "Zoom out", "확대": "Zoom in", "정보": "Info", "키·설정": "Keys", "◀ 사진": "◀ Photo",
    "AF 100%": "AF 100%", "사진 ▶": "Photo ▶", "나머지 Fail": "Rest Fail", "맞춤 ↔ 100%": "Fit ↔ 100%",
    "이전·다음 그룹": "Previous·next burst", "빠른 태그 (이 사진)": "Quick tag (this photo)",
    "빠른 태그 (그룹 전체)": "Quick tag (whole burst)", "새 태그  ·  ⇧Enter 그룹 전체": "New tag  ·  ⇧Enter whole burst",
    "저장하고 닫기": "Save and close", "휠": "Wheel", "사진 넘기기": "Browse photos",
    "가로 휠 / {alt}휠": "Side wheel / {alt}wheel", "확대·축소": "Zoom", "드래그": "Drag", "움직이기": "Pan",
    "스트립·막대 클릭": "Click strip / bar", "그 사진으로": "Jump there", "왼손 키   ·   H 닫기": "Left-hand keys   ·   H to close",
}
