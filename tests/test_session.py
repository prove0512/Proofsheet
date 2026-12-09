"""Session(셀렉 로직) 테스트. 그룹: b1=[1,2,3,4], b2=[5], b3=[6,7]"""
import sqlite3

import pytest

from core.config import Config
from core.db import DB_NAME
from core.library import Library
from core.models import PICK, REJECT, UNDECIDED
from core.session import Session
from tests.test_library import FakeExif, make_folder


@pytest.fixture
def ses(tmp_path):
    lib = Library(make_folder(tmp_path / "d"), create=True)
    lib.scan(runner=FakeExif())
    yield Session(lib)
    lib.close()


def states(s):
    return "".join({PICK: "P", REJECT: "F", UNDECIDED: "."}[p.state] for p in s.photos)


def test_navigation(ses):
    assert ses.current.stem == "DSC_0001" and ses.group_index == 0
    ses.move(2)
    assert ses.index_in_group == 2
    ses.move_group(1)
    assert ses.current.stem == "DSC_0005"
    ses.move_group(1)
    assert ses.current.stem == "DSC_0006"
    ses.move_group(5)                      # 끝에서 멈춤
    assert ses.current.stem == "DSC_0006"
    ses.move(10)
    assert ses.current.stem == "DSC_0007"
    ses.move_group(-1)
    assert ses.current.stem == "DSC_0005"


def test_pass_then_fail_rest(ses):
    ses.mark(PICK)                         # 1 Pass → 자동으로 2
    assert ses.current.stem == "DSC_0002"
    ses.move(1)
    ses.mark(PICK)                         # 3 Pass
    n = ses.fail_rest()                    # 2, 4 Fail → 다음 그룹(5)
    assert n == 2 and states(ses) == "PFPF..."
    assert ses.current.stem == "DSC_0005"


def test_toggle_and_undo(ses):
    ses.auto_advance = False
    ses.toggle_mark(PICK)
    assert ses.current.state == PICK
    ses.toggle_mark(PICK)                  # 다시 누르면 취소
    assert ses.current.state == UNDECIDED
    ses.mark(REJECT)
    ses.fail_rest()                        # 2,3,4 Fail
    assert states(ses) == "FFFF..."
    ses.undo()                             # fail_rest 취소 → 2,3,4 미정, 그 사진으로 이동
    assert states(ses) == "F......" and ses.current.stem == "DSC_0002"
    ses.undo()
    ses.undo()
    ses.undo()
    assert states(ses) == "......." and not ses.can_undo


def test_rating_and_tags_persist(ses, tmp_path):
    ses.rate(3)
    assert ses.current.rating == 3
    ses.rate(3)                            # 같은 별점 다시 → 0
    assert ses.current.rating == 0
    ses.rate(5)
    assert ses.toggle_tag("탐조") is True
    ses.add_tag("레이스", photos=ses.burst.photos)
    assert ses.toggle_tag("탐조") is False
    ses.undo()                             # 탐조 떼기 취소
    assert ses.current.tags == {"탐조", "레이스"}

    lib2 = Library(tmp_path / "d")
    p = lib2.photos()[0]
    assert p.rating == 5 and p.tags == {"탐조", "레이스"}
    assert len(lib2.find_tag("레이스")) == 4
    assert sorted(lib2.all_tag_names()) == ["레이스", "탐조"]
    lib2.close()


def test_reload_keeps_position(ses):
    ses.move(5)
    ses.lib.regroup(0.3)
    ses.reload()
    assert ses.current.stem == "DSC_0006"


def test_v1_database_migrates(tmp_path):
    """별점 칼럼이 없던 v1 DB(이미 scan 해 둔 폴더)도 열리면 자동으로 v2가 된다."""
    folder = make_folder(tmp_path / "old")
    with Library(folder, create=True) as lib:
        lib.scan(runner=FakeExif())
    con = sqlite3.connect(folder / DB_NAME)
    con.executescript("ALTER TABLE photos DROP COLUMN rating; DELETE FROM settings "
                      "WHERE key IN ('library_id', 'revision'); PRAGMA user_version = 1;")
    con.close()
    import shutil
    from core.paths import libraries_dir
    shutil.rmtree(libraries_dir())            # 이 맥에는 SSD 사본이 없는 상태 (예전 버전 DB)
    with Library(folder) as lib:
        assert lib.photos()[0].rating == 0
        lib.set_rating(lib.photos()[:1], 4)
        assert lib.photos()[0].rating == 4


def test_config_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("BURSTCULL_CONFIG", str(tmp_path / "c.json"))
    c = Config.load()
    assert c.quick_tags == [] and not c.advance_after_mark
    for i in range(12):
        c.add_quick_tag(f"t{i}")
    assert len(c.quick_tags) == 9 and not c.add_quick_tag("t0")
    c.remove_quick_tag("t3")
    c.save()
    assert Config.load().quick_tags == ["t0", "t1", "t2", "t4", "t5", "t6", "t7", "t8"]


def test_step_cycles_inside_burst(ses):
    ses.auto_advance = False
    ses.move(3)                                    # 그룹 0의 마지막(4)
    assert ses.step(1) == "wrapped" and ses.current.stem == "DSC_0001"
    assert ses.step(-1) == "wrapped" and ses.current.stem == "DSC_0004"
    ses.move_group(1)                              # 단독 사진(5)은 그냥 다음으로
    assert ses.step(1) == "moved" and ses.current.stem == "DSC_0006"


def test_auto_advance_stops_at_burst_end(ses):
    ses.move(3)
    ses.mark(PICK)
    assert ses.current.stem == "DSC_0004" and ses.stopped_at_end


def test_reference_and_next_undecided(ses):
    ses.auto_advance = False
    assert ses.reference().stem == "DSC_0002"     # Pass 없음 → 현재가 아닌 첫 장
    ses.move(2)
    ses.mark(PICK)                                 # 3 Pass
    ses.move(-2)
    assert ses.reference().stem == "DSC_0003"
    ses.mark(REJECT)
    ses.next_undecided()
    assert ses.current.stem == "DSC_0002"


def test_reference_for_single_is_nearest_pass(ses):
    ses.auto_advance = False
    ses.move_group(1)                              # 단독 사진(5)
    assert ses.reference() is None                 # Pass가 하나도 없으면 비교 못 함
    ses.move(-3)
    ses.mark(PICK)                                 # 2 Pass
    ses.move(3)
    assert ses.current.stem == "DSC_0005" and ses.reference().stem == "DSC_0002"


def test_toggle_group_tag(ses):
    ses.add_tag("a")                               # 1장만 이미 있음
    added, n = ses.toggle_group_tag("a")
    assert added and n == 3 and all("a" in p.tags for p in ses.burst.photos)
    added, n = ses.toggle_group_tag("a")
    assert not added and n == 4 and not any("a" in p.tags for p in ses.burst.photos)
    ses.undo()
    assert all("a" in p.tags for p in ses.burst.photos)
