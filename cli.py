"""터미널용 Proofsheet. 모든 작업은 core.library.Library 를 통해서만 한다.

셀렉 결과(proofsheet.db)는 사진 폴더 안에 저장된다.

자주 쓰는 순서:
    python cli.py scan    ~/Pictures/2026-12-01            # 폴더 등록 + 그룹 목록
    python cli.py list    ~/Pictures/2026-12-01 -d         # 그룹 안 사진까지
    python cli.py pick    ~/Pictures/2026-12-01 12 15 b7   # 픽 (12번, 15번, 7번 그룹 전체)
    python cli.py reject  ~/Pictures/2026-12-01 b3-b5      # 제외
    python cli.py clear   ~/Pictures/2026-12-01 12         # 미정으로 되돌리기
    python cli.py tag     ~/Pictures/2026-12-01 탐조 120-185
    python cli.py extract  ~/Pictures/2026-12-01           # NEF만 있으면 내장 JPEG 꺼내기
    python cli.py organize ~/Pictures/2026-12-01           # JPEG/RAW × Pass/Fail 로 정리
    python cli.py find 탐조 ~/Pictures                      # 여러 날짜 폴더에서 태그 검색
    python cli.py cache   /Volumes/하드/2026-12-01          # 프록시를 SSD에 미리 만들어 두기
    python cli.py cache                                    # 캐시 사용량

사진 지정 방법:  all | b3 | b3-b7 | 12 | 12-19 | DSC_0012-DSC_0019 | DSC_0012
python cli.py 폴더  처럼 명령 없이 쓰면 scan 과 같다.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time


from core.exif import describe
from core.library import Library, find_libraries
from core.config import Config
from core.extract import extract_jpegs, needs_jpeg
from core.proxy import FULL, SMALL, ProxyStore
from core.organize import apply_moves, plan_moves
from core.models import PICK, REJECT, STATE_MARK, STATES, UNDECIDED

COMMANDS = {"scan", "list", "pick", "reject", "clear", "tag", "untag",
            "find", "tags", "regroup", "organize", "extract", "cache"}


# ---------- 출력 도우미 ----------

def burst_line(b) -> str:
    first, last = b.photos[0], b.photos[-1]
    when = b.start.strftime("%m-%d %H:%M:%S.%f")[:-4] if b.start else "시각 없음"
    span = f"{(b.end - b.start).total_seconds():.2f}s" if b.start else "-"
    names = first.stem if len(b) == 1 else f"{first.stem} ~ {last.stem}"
    states = " ".join(f"{STATE_MARK[s]}{b.count(s)}" for s in (PICK, REJECT) if b.count(s))
    return f"{'[b' + str(b.index) + ']':<7} {when}  {len(b):>3}장  {span:>7}  {names:<25} {states}"


def photo_line(p, prev=None, meta=False) -> list[str]:
    d = describe(p.meta)
    gap = ""
    if prev and prev.taken_at and p.taken_at:
        gap = f"+{(p.taken_at - prev.taken_at).total_seconds():.2f}s"
    tags = f"  #{' #'.join(sorted(p.tags))}" if p.tags else ""
    tags = (f"  {'★' * p.rating}" if p.rating else "") + tags
    lines = [f"   {STATE_MARK[p.state]} {p.stem:<12} {p.kind:<7} {d['셔터']:>7} {d['조리개']:>6}"
             f" {d['ISO']:>9}  {gap:>7}{tags}"]
    if meta:
        lines.append(f"       촬영 {d['촬영(Original)']}  기록 {d['기록(Digitized)']}"
                     f"  수정 {d['수정(EXIF)']}  시간대 {d['시간대']} (서머타임 {d['서머타임']})")
        lines.append(f"       파일수정 {d['파일수정']}  파일생성 {d['파일생성']}"
                     f"  셔터카운트 {d['셔터카운트']}  {d['기종']}")
    return lines


def print_bursts(bursts, detail=False, meta=False, singles=False, only_state=None) -> None:
    hidden = 0
    for b in bursts:
        photos = [p for p in b.photos if only_state is None or p.state == only_state]
        if not photos:
            continue
        if len(b) == 1 and not singles and only_state is None:
            hidden += 1
            continue
        print(burst_line(b))
        if detail or meta:
            prev = None
            for p in photos:
                print("\n".join(photo_line(p, prev, meta)))
                prev = p
            print()
    total = sum(len(b) for b in bursts)
    counts = {s: sum(b.count(s) for b in bursts) for s in STATES}
    print(f"\n사진 {total}장 · 그룹 {len(bursts)}개 (연사 {sum(len(b) > 1 for b in bursts)}개)"
          f"  |  ✓픽 {counts[PICK]}  ✗제외 {counts[REJECT]}  ·미정 {counts[UNDECIDED]}"
          + (f"\n단독 사진 {hidden}장은 숨김 — --singles 로 표시" if hidden else ""))


def write_csv(path: str, bursts) -> None:
    """모든 사진의 메타데이터를 CSV로. 엑셀/넘버스에서 열 수 있게 UTF-8 BOM 포함."""
    rows = []
    for b in bursts:
        for p in b.photos:
            rows.append({"그룹": b.index, "파일": p.stem, "종류": p.kind, "상태": p.state,
                         "별점": p.rating,
                         "태그": " ".join(sorted(p.tags)), **describe(p.meta),
                         **{f"raw:{k}": v for k, v in p.meta.items() if k != "SourceFile"}})
    fields: list[str] = []
    for r in rows:
        fields += [k for k in r if k not in fields]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


# ---------- 명령 ----------

def cmd_scan(a) -> None:
    t0 = time.perf_counter()
    with Library(a.folder, create=True) as lib:
        if a.gap == "auto":
            lib.db.set_setting("gap_mode", "auto")
        r = lib.scan(gap=None if a.gap == "auto" else a.gap, prune=a.prune)
        print(f"사진 {r.total}장 — 새로 등록 {r.new}, 변경 {r.updated}, "
              f"그대로 {r.total - r.new - r.updated}"
              f"  ({time.perf_counter() - t0:.2f}s, 그룹 간격 {r.gap}s)")
        if r.missing:
            print(f"⚠ 폴더에서 사라진 사진 {len(r.missing)}장 (예: {r.missing[0]})"
                  + ("  → DB에서 지움" if a.prune else "  — DB에서 지우려면 --prune"))
        for d in r.duplicates[:5]:
            print(f"⚠ 같은 이름 파일이 또 있음, 무시: {d.relative_to(lib.root)}")
        bursts = lib.bursts()
    no_time = [p for b in bursts for p in b.photos if p.taken_at is None]
    if no_time:
        print(f"⚠ 촬영 시각을 못 읽은 사진 {len(no_time)}장 (예: {no_time[0].stem})")
    print()
    print_bursts(bursts, singles=a.singles)


def cmd_list(a) -> None:
    with Library(a.folder) as lib:
        bursts = lib.bursts()
        if a.groups:
            wanted = {p.id for p in lib.select(a.groups)}
            bursts = [b for b in bursts if any(p.id in wanted for p in b.photos)]
    print_bursts(bursts, detail=a.detail or bool(a.groups) or bool(a.state), meta=a.meta,
                 singles=a.singles or bool(a.groups), only_state=a.state)
    if a.csv:
        write_csv(a.csv, bursts)
        print(f"CSV 저장: {a.csv}")


def cmd_state(a) -> None:
    state = {"pick": PICK, "reject": REJECT, "clear": UNDECIDED}[a.command]
    with Library(a.folder) as lib:
        photos = lib.select(a.targets)
        lib.set_state(photos, state)
    print(f"{STATE_MARK[state]} {len(photos)}장 → {state}:  {summarize(photos)}")


def cmd_tag(a) -> None:
    with Library(a.folder) as lib:
        photos = lib.select(a.targets)
        if a.command == "tag":
            lib.add_tag(photos, a.tag)
        else:
            lib.remove_tag(photos, a.tag)
    verb = "추가" if a.command == "tag" else "제거"
    print(f"#{a.tag} {verb}: {len(photos)}장  {summarize(photos)}")


def cmd_tags(a) -> None:
    with Library(a.folder) as lib:
        for name, n in lib.tag_counts():
            print(f"#{name:<15} {n}장")


def cmd_find(a) -> None:
    folders = find_libraries(a.root)
    total = 0
    for folder in folders:
        with Library(folder) as lib:
            photos = lib.find_tag(a.tag)
        if not photos:
            continue
        print(f"\n{folder}")
        for p in photos:
            when = p.taken_at.strftime("%Y-%m-%d %H:%M:%S") if p.taken_at else "시각 없음"
            print(f"   {STATE_MARK[p.state]} {p.stem:<12} {when}  {p.kind}")
        total += len(photos)
    print(f"\n#{a.tag}: {total}장  (검색한 폴더 {len(folders)}개)")


def cmd_regroup(a) -> None:
    with Library(a.folder) as lib:
        used = lib.regroup(None if a.gap == "auto" else a.gap)
        bursts = lib.bursts()
    print(f"그룹 간격을 {used}s{' (자동)' if a.gap == 'auto' else ''} 로 다시 묶었어요.\n")
    print_bursts(bursts)


def cmd_organize(a) -> None:
    with Library(a.folder) as lib:
        moves = plan_moves(lib, flatten=a.flatten)
        if not moves:
            print("옮길 파일이 없어요. 이미 정리된 상태예요.")
            return
        # 어디로 몇 개 가는지 요약
        summary: dict[str, int] = {}
        for m in moves:
            dest = m.dst.parent.relative_to(lib.root).as_posix()
            dest = "(폴더 바로 아래)" if dest == "." else dest
            summary[dest] = summary.get(dest, 0) + 1
        print(f"{lib.root}")
        for dest, n in sorted(summary.items()):
            print(f"   → {dest:<18} {n}개")
        if not a.yes:
            if input(f"파일 {len(moves)}개를 옮길까요? [y/N] ").strip().lower() != "y":
                print("취소했어요.")
                return
        done, skipped = apply_moves(lib, moves)
    print(f"옮김 {len(done)}개" + (f", 건너뜀 {len(skipped)}개 (같은 이름 파일이 이미 있음)" if skipped else ""))
    for m in skipped[:5]:
        print(f"   건너뜀: {m.src.name} → {m.dst.parent.name}/")


def cmd_extract(a) -> None:
    with Library(a.folder) as lib:
        todo = needs_jpeg(lib.photos())
        if not todo:
            print("JPEG가 없는 NEF가 없어요.")
            return
        print(f"JPEG가 없는 NEF {len(todo)}장 → 내장 JPEG 꺼내는 중...")
        t0 = time.perf_counter()
        made, failed = extract_jpegs(
            lib, todo, progress=lambda tag, i, n: print(f"\r   {tag}: {i}/{n}   ", end="", flush=True))
        print("\r" + " " * 40 + "\r", end="")
        mb = sum(f.stat().st_size for f in made) / 1e6
        print(f"만든 JPEG {len(made)}장 ({mb:.0f}MB, {time.perf_counter() - t0:.1f}s)"
              + (f", 미리보기가 없어 실패 {len(failed)}장" if failed else ""))
        for p in failed[:5]:
            print(f"   실패: {p.stem}")
        r = lib.scan()
    print(f"다시 스캔: 사진 {r.total}장, 갱신 {r.updated}장")


def cmd_cache(a) -> None:
    store = ProxyStore(limit_gb=Config.load().cache_limit_gb)
    if a.clear:
        print(f"캐시 비움: {store.clear() / 1e9:.2f}GB")
        return
    if a.folder:
        with Library(a.folder) as lib:
            photos = lib.photos()
        t0 = time.perf_counter()
        for kind, label in ((SMALL, "작은 미리보기"), (FULL, "원본 크기")):
            made = failed = 0
            for i, p in enumerate(photos, 1):
                existed = store.get(p, kind) is not None
                path = store.build(p, kind)
                made += path is not None and not existed
                failed += path is None
                print(f"\r   {label}: {i}/{len(photos)}   ", end="", flush=True)
            print(f"\r   {label}: 새로 {made}장" + (f", 못 만듦 {failed}장" if failed else "") + " " * 10)
        keep = {store.path(p, k) for p in photos for k in (SMALL, FULL)}
        freed = store.evict(keep=keep)
        print(f"완료 {time.perf_counter() - t0:.1f}s" + (f" · 한도 초과로 옛 캐시 {freed / 1e9:.2f}GB 정리" if freed else ""))
    n, size = store.usage()
    print(f"캐시: {n}개 파일, {size / 1e9:.2f}GB / 한도 {store.limit / 1024**3:.0f}GB  ({store.root})")


def summarize(photos) -> str:
    if not photos:
        return ""
    names = [p.stem for p in photos]
    return ", ".join(names) if len(names) <= 6 else f"{names[0]} … {names[-1]}"


# ---------- 인자 ----------

def _gap(text: str):
    """'--gap 0.5' → 0.5,  '--gap auto' → 'auto'"""
    return "auto" if text.lower() == "auto" else float(text)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Proofsheet — 연사 그룹 단위 사진 셀렉션")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="폴더를 등록/갱신하고 그룹 목록 출력")
    p.add_argument("folder")
    p.add_argument("--gap", type=_gap, help="같은 그룹으로 볼 최대 간격(초) 또는 auto. 기본: 자동, 정하면 폴더에 기억")
    p.add_argument("--singles", action="store_true", help="1장짜리 그룹도 표시")
    p.add_argument("--prune", action="store_true", help="폴더에서 사라진 사진을 DB에서도 지움")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("list", help="저장된 그룹/사진 보기 (EXIF 다시 안 읽음)")
    p.add_argument("folder")
    p.add_argument("groups", nargs="*", help="특정 그룹/사진만 (예: b3 b5 또는 12-19)")
    p.add_argument("-d", "--detail", action="store_true", help="그룹 안 사진까지 표시")
    p.add_argument("--meta", action="store_true", help="노출·시간 정보 전부")
    p.add_argument("--singles", action="store_true", help="1장짜리 그룹도 표시")
    p.add_argument("--state", choices=STATES, help="이 상태인 사진만")
    p.add_argument("--csv", metavar="FILE", help="CSV로 저장")
    p.set_defaults(func=cmd_list)

    for name, desc in (("pick", "픽"), ("reject", "제외"), ("clear", "미정으로 되돌리기")):
        p = sub.add_parser(name, help=f"사진을 {desc}")
        p.add_argument("folder")
        p.add_argument("targets", nargs="+", help="all | b3 | b3-b7 | 12 | 12-19 | DSC_0012")
        p.set_defaults(func=cmd_state)

    for name, desc in (("tag", "태그 붙이기"), ("untag", "태그 떼기")):
        p = sub.add_parser(name, help=desc)
        p.add_argument("folder")
        p.add_argument("tag")
        p.add_argument("targets", nargs="+")
        p.set_defaults(func=cmd_tag)

    p = sub.add_parser("tags", help="폴더의 태그 목록")
    p.add_argument("folder")
    p.set_defaults(func=cmd_tags)

    p = sub.add_parser("find", help="여러 사진 폴더에서 태그로 찾기")
    p.add_argument("tag")
    p.add_argument("root", nargs="?", default=".", help="이 폴더 아래 전부 검색 (기본: 현재 폴더)")
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("regroup", help="그룹 간격 기준을 바꿔 다시 묶기 (셀렉/태그는 유지)")
    p.add_argument("folder")
    p.add_argument("--gap", type=_gap, required=True, help="초 단위 숫자 또는 auto")
    p.set_defaults(func=cmd_regroup)

    p = sub.add_parser("extract", help="JPEG 없는 NEF에서 내장 JPEG를 꺼내 짝 파일로 만들기")
    p.add_argument("folder")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("cache", help="SSD 프록시 캐시 만들기 / 사용량 보기")
    p.add_argument("folder", nargs="?", help="이 폴더의 프록시를 미리 만듦 (생략하면 사용량만)")
    p.add_argument("--clear", action="store_true", help="캐시 전부 지우기")
    p.set_defaults(func=cmd_cache)

    p = sub.add_parser("organize", help="셀렉 결과대로 JPEG/RAW × Pass/Fail 폴더로 정리")
    p.add_argument("folder")
    p.add_argument("-y", "--yes", action="store_true", help="확인 없이 바로 실행")
    p.add_argument("--flatten", action="store_true", help="정리를 되돌려 전부 폴더 바로 아래로")
    p.set_defaults(func=cmd_organize)
    return ap


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # 'python cli.py 폴더' 처럼 명령을 생략하면 scan 으로
    if argv and not argv[0].startswith("-") and argv[0] not in COMMANDS:
        argv.insert(0, "scan")

    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (LookupError, ValueError, NotADirectoryError, RuntimeError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n중단했어요.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
