"""SSD 작업 DB ↔ 사진 폴더 사본 동기화 테스트."""
import shutil
import sqlite3

from core.db import DB_NAME
from core.library import Library
from core.models import PICK, REJECT
from core.paths import libraries_dir
from core.store import read_identity
from tests.test_library import FakeExif, make_folder


def opened(tmp_path):
    folder = make_folder(tmp_path / "d")
    lib = Library(folder, create=True)
    lib.scan(runner=FakeExif())
    return folder, lib


def test_work_db_on_ssd_and_copy_in_folder(tmp_path):
    folder, lib = opened(tmp_path)
    assert lib.db.path.parent == libraries_dir()
    assert (folder / DB_NAME).exists()                       # scan 직후 사본 생성
    lib.set_state(lib.select(["1"]), PICK)
    assert lib.db.dirty
    rev = lib.db.revision
    lib.close()                                              # 닫을 때 사본에 반영
    ident = read_identity(folder / DB_NAME)
    assert ident.library_id == lib.library_id and ident.revision == rev


def test_restore_after_pc_reset(tmp_path):
    folder, lib = opened(tmp_path)
    lib.set_state(lib.select(["2"]), REJECT)
    lib.close()
    shutil.rmtree(libraries_dir())                           # PC 리셋: SSD 쪽 사라짐
    with Library(folder) as lib2:
        assert lib2.select(["2"])[0].state == REJECT


def test_newer_folder_copy_wins(tmp_path):
    folder, lib = opened(tmp_path)
    lib.close()
    # 다른 맥에서 이 폴더를 열어 셀렉했다고 가정: 폴더 사본만 더 최신
    con = sqlite3.connect(folder / DB_NAME)
    con.execute("UPDATE photos SET state = 'pick' WHERE stem = 'DSC_0003'")
    con.execute("UPDATE settings SET value = value + 5 WHERE key = 'revision'")
    con.commit()
    con.close()
    with Library(folder) as lib2:
        assert lib2.select(["3"])[0].state == PICK


def test_newer_ssd_copy_wins(tmp_path):
    folder, lib = opened(tmp_path)
    lib.set_state(lib.select(["4"]), PICK)
    lib.db.dirty = False                                     # 사본 반영 실패 상황 흉내
    lib.db.close()
    with Library(folder) as lib2:                            # 폴더 사본은 옛것이지만
        assert lib2.select(["4"])[0].state == PICK           # SSD 쪽이 최신이라 그걸 씀


def test_folder_unavailable_keeps_working(tmp_path, monkeypatch):
    folder, lib = opened(tmp_path)
    import core.library as L
    def boom(conn, root):
        raise OSError("하드가 빠짐")
    monkeypatch.setattr(L, "mirror_to", boom)
    lib.set_state(lib.select(["1"]), PICK)
    assert lib.sync() is False and lib.db.dirty              # 실패해도 계속 셀렉 가능
    monkeypatch.undo()
    assert lib.sync() is True and not lib.db.dirty           # 다시 꽂히면 반영
    lib.close()


def test_folder_without_copy_uses_index(tmp_path):
    folder, lib = opened(tmp_path)
    lib.set_state(lib.select(["1"]), PICK)
    lib.close()
    (folder / DB_NAME).unlink()                              # 사본을 지워도 (또는 읽기 전용 카드)
    with Library(folder) as lib2:
        assert lib2.select(["1"])[0].state == PICK


def test_no_tmp_left_behind(tmp_path):
    folder, lib = opened(tmp_path)
    lib.close()
    assert sorted(p.name for p in folder.iterdir() if p.name.startswith(".")) == []


def test_folder_summary_is_read_only(tmp_path):
    from core.proxy import FULL, ProxyStore
    from core.store import folder_summary
    from tests.test_proxy import fake_nef
    folder = tmp_path / "d"
    folder.mkdir()
    assert folder_summary(folder).has_db is False
    assert sorted(p.name for p in folder.iterdir()) == []          # 들여다보기만 해도 아무것도 안 생김

    folder, lib = opened(tmp_path / "x")
    lib.set_state(lib.select(["b1"]), REJECT)
    lib.set_state(lib.select(["2"]), PICK)
    lib.set_rating(lib.select(["2"]), 4)
    lib.add_tag(lib.select(["2"]), "탐조")
    lib.close()
    s = folder_summary(folder)
    assert (s.has_db, s.total, s.pick, s.reject, s.undecided, s.rated, s.tags, s.groups) == \
           (True, 7, 1, 3, 3, 1, 1, 3)

    store = ProxyStore(tmp_path / "proxies")
    p = fake_nef(tmp_path / "DSC_0009.NEF", 9)
    store.build(p, FULL)
    assert folder_summary(folder, store.root).cached == 0               # 다른 사진의 캐시는 안 셈


def test_folder_cover_prefers_best_pass(tmp_path):
    from core.proxy import ProxyStore
    from core.store import folder_cover
    from tests.test_proxy import fake_nef
    folder = tmp_path / "f"
    folder.mkdir()
    for n in (1, 2, 3):
        fake_nef(folder / f"DSC_000{n}.NEF", n)                # 진짜 JPEG가 심긴 가짜 NEF
    def runner(paths):
        out = []
        for path in paths:
            n = int(path[-5])
            meta = fake_nef(tmp_path / "tmp.NEF", n).meta     # 같은 구조의 위치 정보
            out.append({"SourceFile": path, "DateTimeOriginal": f"2026:01:01 10:00:0{n}", **meta})
        return out
    lib = Library(folder, create=True)
    lib.scan(runner=runner)
    store = ProxyStore(tmp_path / "proxies")
    assert folder_cover(folder, store) is not None             # Pass 없으면 첫 장
    lib.set_state(lib.select(["2", "3"]), PICK)
    lib.set_rating(lib.select(["3"]), 5)
    lib.close()
    with Library(folder) as lib2:
        best = lib2.select(["3"])[0]                           # 별점 5인 Pass
    assert folder_cover(folder, store) == store.path(best, "small")
    assert folder_cover(tmp_path / "nothing", store) is None


def test_old_db_name_is_adopted(tmp_path):
    from core.db import folder_db
    (tmp_path / "burstcull.db").write_bytes(b"x")
    assert folder_db(tmp_path) == tmp_path / DB_NAME
    assert (tmp_path / DB_NAME).exists() and not (tmp_path / "burstcull.db").exists()
