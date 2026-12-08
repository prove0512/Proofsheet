"""DB + Library + 대상 지정 + 정리 테스트 (exiftool 대신 가짜 runner 사용).  실행: pytest"""
from datetime import datetime, timedelta
import shutil

import pytest

from core.db import DB_NAME
from core.library import Library, find_libraries
from core.models import PICK, REJECT, UNDECIDED
from core.organize import apply_moves, plan_moves

BASE = datetime(2026, 12, 1, 10, 0, 0)
# 파일 번호 → 촬영 시각(초).  1~4: 연사, 5: 단독, 6~7: 연사
OFFSETS = {1: 0, 2: 0.25, 3: 0.5, 4: 0.75, 5: 10, 6: 20, 7: 20.4}


class FakeExif:
    """exiftool 흉내. 몇 번 불렸는지, 몇 장을 읽었는지 기록."""

    def __init__(self):
        self.calls = 0
        self.files = 0

    def __call__(self, paths):
        self.calls += 1
        self.files += len(paths)
        out = []
        for p in paths:
            n = int(p[-8:-4])
            t = BASE + timedelta(seconds=OFFSETS[n])
            out.append({"SourceFile": p, "DateTimeOriginal": t.strftime("%Y:%m:%d %H:%M:%S"),
                        "SubSecTimeOriginal": f"{t.microsecond // 10000:02}",
                        "ShutterCount": 1000 + n, "ExposureTime": 0.001, "FNumber": 5.6, "ISO": 400})
        return out


def make_folder(path):
    path.mkdir(parents=True)
    for n in OFFSETS:
        (path / f"DSC_{n:04}.NEF").write_bytes(b"raw")
        (path / f"DSC_{n:04}.JPG").write_bytes(b"jpg")
    return path


@pytest.fixture
def lib(tmp_path):
    folder = make_folder(tmp_path / "2026-12-01")
    lib = Library(folder, create=True)
    lib.scan(runner=FakeExif())
    yield lib
    lib.close()


def stems(photos):
    return [p.stem[-1] for p in photos]


def test_db_lives_in_photo_folder(lib):
    assert (lib.root / DB_NAME).exists()
    assert [len(b) for b in lib.bursts()] == [4, 1, 2]


def test_unscanned_folder_errors(tmp_path):
    with pytest.raises(LookupError):
        Library(tmp_path)


def test_rescan_reads_only_changed(lib):
    fake = FakeExif()
    r = lib.scan(runner=fake)
    assert fake.calls == 0 and (r.new, r.updated) == (0, 0)

    (lib.root / "DSC_0003.NEF").write_bytes(b"raw-edited")    # 크기 변경
    (lib.root / "DSC_0005.NEF").unlink()                      # NEF만 삭제 → JPG만 남음
    fake = FakeExif()
    r = lib.scan(runner=fake)
    assert fake.files == 2 and r.updated == 2
    assert {p.stem: p.kind for p in lib.photos()}["DSC_0005"] == "JPG"


def test_missing_and_prune(lib):
    for ext in ("NEF", "JPG"):
        (lib.root / f"DSC_0007.{ext}").unlink()
    r = lib.scan(runner=FakeExif())
    assert r.missing == ["dsc_0007"] and len(lib.photos()) == 7
    lib.scan(prune=True, runner=FakeExif())
    assert len(lib.photos()) == 6


def test_state_and_tags_survive_rescan_and_regroup(lib):
    lib.set_state(lib.select(["b1"]), REJECT)
    lib.set_state(lib.select(["2"]), PICK)
    lib.add_tag(lib.select(["DSC_0001-DSC_0003"]), "탐조")

    (lib.root / "DSC_0002.JPG").write_bytes(b"changed")
    lib.scan(runner=FakeExif())
    lib.regroup(gap=0.3)

    by = {p.stem: p for p in lib.photos()}
    assert by["DSC_0002"].state == PICK
    assert by["DSC_0001"].state == REJECT
    assert by["DSC_0005"].state == UNDECIDED
    assert stems(lib.find_tag("탐조")) == ["1", "2", "3"]
    assert lib.tag_counts() == [("탐조", 3)]
    lib.remove_tag(lib.select(["1"]), "탐조")
    assert len(lib.find_tag("탐조")) == 2


def test_gap_is_remembered(tmp_path):
    folder = make_folder(tmp_path / "d")
    with Library(folder, create=True) as lib:
        lib.scan(gap=0.3, runner=FakeExif())
    with Library(folder) as lib:                                # 다시 열어도
        lib.scan(runner=FakeExif())
        assert lib.gap == 0.3
        assert [len(b) for b in lib.bursts()] == [4, 1, 1, 1]   # 6·7번(0.4s 간격)이 갈라짐


def test_select_tokens(lib):
    assert stems(lib.select(["b3"])) == ["6", "7"]
    assert stems(lib.select(["b1-b2"])) == ["1", "2", "3", "4", "5"]
    assert stems(lib.select(["b2-3"])) == ["5", "6", "7"]
    assert stems(lib.select(["2-4"])) == ["2", "3", "4"]
    assert stems(lib.select(["7", "1"])) == ["1", "7"]
    assert stems(lib.select(["dsc_0005"])) == ["5"]
    assert len(lib.select(["all"])) == 7
    with pytest.raises(ValueError):
        lib.select(["99"])


# ---------- 정리 ----------

def files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                  if p.is_file() and p.name != DB_NAME)


def test_organize_layout_and_rescan(lib):
    lib.set_state(lib.select(["1", "2"]), PICK)
    lib.set_state(lib.select(["3"]), REJECT)
    done, skipped = apply_moves(lib, plan_moves(lib))
    assert len(done) == 14 and not skipped

    f = files(lib.root)
    assert "RAW/Pass/DSC_0001.NEF" in f and "JPEG/Pass/DSC_0002.JPG" in f
    assert "RAW/Fail/DSC_0003.NEF" in f and "JPEG/Fail/DSC_0003.JPG" in f
    assert "RAW/DSC_0005.NEF" in f and "JPEG/DSC_0005.JPG" in f
    assert not any("/" not in x for x in f)                     # 폴더 바로 아래엔 사진 없음

    # 옮긴 뒤 다시 스캔해도 EXIF 다시 안 읽고, 셀렉 상태 그대로
    fake = FakeExif()
    r = lib.scan(runner=fake)
    assert fake.calls == 0 and r.total == 7 and not r.missing
    assert {p.stem: p.state for p in lib.photos()}["DSC_0003"] == REJECT
    assert plan_moves(lib) == []                                # 이미 정리됨


def test_organize_follows_state_change_and_flatten(lib):
    lib.set_state(lib.select(["1"]), PICK)
    apply_moves(lib, plan_moves(lib))
    lib.set_state(lib.select(["1"]), REJECT)                    # 마음이 바뀜
    apply_moves(lib, plan_moves(lib))
    assert "RAW/Fail/DSC_0001.NEF" in files(lib.root)
    assert not (lib.root / "RAW/Pass").exists()                 # 빈 폴더는 정리

    apply_moves(lib, plan_moves(lib, flatten=True))             # 원래대로
    assert all("/" not in x for x in files(lib.root))
    assert not (lib.root / "RAW").exists()


def test_organize_never_overwrites(lib):
    lib.set_state(lib.select(["1"]), PICK)
    (lib.root / "JPEG/Pass").mkdir(parents=True)
    (lib.root / "JPEG/Pass/DSC_0001.JPG").write_bytes(b"other")
    done, skipped = apply_moves(lib, plan_moves(lib))
    assert [m.src.name for m in skipped] == ["DSC_0001.JPG"]
    assert (lib.root / "JPEG/Pass/DSC_0001.JPG").read_bytes() == b"other"
    assert (lib.root / "DSC_0001.JPG").exists()


def test_folder_can_be_moved(lib, tmp_path):
    lib.set_state(lib.select(["1"]), PICK)
    apply_moves(lib, plan_moves(lib))
    lib.close()
    moved = tmp_path / "외장하드" / "2026-12-01"
    moved.parent.mkdir()
    shutil.move(str(lib.root), moved)
    with Library(moved) as lib2:
        fake = FakeExif()
        lib2.scan(runner=fake)
        assert fake.calls == 0
        p = lib2.select(["1"])[0]
        assert p.state == PICK and p.nef == moved / "RAW/Pass/DSC_0001.NEF"


def test_find_libraries(tmp_path):
    for day in ("2026-12-01", "2026-12-02"):
        with Library(make_folder(tmp_path / "photos" / day), create=True) as lib:
            lib.scan(runner=FakeExif())
            lib.add_tag(lib.select(["b3"]), "비행기")
    found = find_libraries(tmp_path / "photos")
    assert [f.name for f in found] == ["2026-12-01", "2026-12-02"]
    assert sum(len(Library(f).find_tag("비행기")) for f in found) == 4


def test_gap_mode_auto_manual(tmp_path):
    folder = make_folder(tmp_path / "g")
    with Library(folder, create=True) as lib:
        lib.scan(runner=FakeExif())
        assert lib.gap_auto                                  # 기본은 자동
        lib.regroup(0.3)
        assert not lib.gap_auto and lib.gap == 0.3           # 값을 정하면 수동
        lib.scan(runner=FakeExif())
        assert lib.gap == 0.3                                # 다시 스캔해도 유지
        used = lib.regroup(None)
        assert lib.gap_auto and used == lib.gap              # 다시 자동으로
