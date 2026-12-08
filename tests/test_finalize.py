"""셀렉 마무리(용량 정리) 테스트. 휴지통 대신 임시 폴더로 옮겨서 확인."""
import shutil

import core.finalize as fin
from core.library import Library
from core.models import PICK, REJECT
from tests.test_library import FakeExif, make_folder

_orig_scan = Library.scan          # 테스트에서 가짜 exiftool로 바꿔 끼우기 전 원본


def setup(tmp_path, nef_only=()):
    folder = make_folder(tmp_path / "d")             # DSC_0001~0007, NEF+JPG
    for n in nef_only:
        (folder / f"DSC_{n:04}.JPG").unlink()        # 이 번호는 NEF만
    lib = Library(folder, create=True)
    lib.scan(runner=FakeExif())
    lib.set_state(lib.select(["1", "2"]), PICK)
    lib.set_state(lib.select(["3", "4"]), REJECT)
    return folder, lib                               # 5, 6, 7 은 미정


def trash_into(bin_dir):
    bin_dir.mkdir()
    def trash(path):
        shutil.move(str(path), bin_dir / path.name)
    return trash


def files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                  if p.is_file() and p.name != "proofsheet.db")


def test_finalize_keeps_pass_raw_deletes_fail_keeps_jpeg_for_undecided(tmp_path, monkeypatch):
    folder, lib = setup(tmp_path)
    monkeypatch.setattr(Library, "scan", lambda self, **k: _orig_scan(self, runner=FakeExif()))
    plan = fin.plan_finalize(lib)
    assert plan.summary()["pass"] == 2 and plan.summary()["fail"] == 2 and plan.summary()["undecided"] == 3
    assert sorted(f.name for f in plan.trash) == ["DSC_0003.JPG", "DSC_0003.NEF", "DSC_0004.JPG",
                                                  "DSC_0004.NEF", "DSC_0005.NEF", "DSC_0006.NEF", "DSC_0007.NEF"]
    moved, problems = fin.apply_finalize(lib, plan, trash=trash_into(tmp_path / "bin"))
    assert moved == 7 and problems == []
    assert files(folder) == ["JPEG/DSC_0005.JPG", "JPEG/DSC_0006.JPG", "JPEG/DSC_0007.JPG",
                             "JPEG/Pass/DSC_0001.JPG", "JPEG/Pass/DSC_0002.JPG",
                             "RAW/Pass/DSC_0001.NEF", "RAW/Pass/DSC_0002.NEF"]
    stems = {p.stem: p for p in lib.photos()}
    assert "DSC_0003" not in stems and "DSC_0004" not in stems      # Fail은 기록에서도 정리
    assert stems["DSC_0005"].kind == "JPG" and stems["DSC_0001"].kind == "NEF+JPG"
    assert len(list((tmp_path / "bin").iterdir())) == 7               # 휴지통에서 되살릴 수 있음


def test_delete_pass_jpeg_option(tmp_path, monkeypatch):
    folder, lib = setup(tmp_path)
    plan = fin.plan_finalize(lib, delete_pass_jpeg=True)
    assert {"DSC_0001.JPG", "DSC_0002.JPG"} <= {f.name for f in plan.trash}


def test_undecided_nef_only_extracts_before_delete(tmp_path, monkeypatch):
    folder, lib = setup(tmp_path, nef_only=(5, 6))
    def fake_extract(lib_, photos):
        made = []
        for p in photos:
            if p.stem == "DSC_0006":
                continue                              # 6번은 내장 JPEG를 못 꺼냈다고 가정
            out = p.nef.with_suffix(".JPG")
            out.write_bytes(b"jpg")
            made.append(out)
        return made, [p for p in photos if p.stem == "DSC_0006"]
    monkeypatch.setattr(fin, "extract_jpegs", fake_extract)
    monkeypatch.setattr(Library, "scan", lambda self, **k: _orig_scan(self, runner=FakeExif()))
    plan = fin.plan_finalize(lib)
    assert sorted(p.stem for p in plan.extract_first) == ["DSC_0005", "DSC_0006"]
    moved, problems = fin.apply_finalize(lib, plan, trash=trash_into(tmp_path / "bin"))
    assert any("DSC_0006" in m for m in problems)                     # 못 꺼낸 사진은
    f = files(folder)
    assert "RAW/DSC_0006.NEF" in f                                    # RAW를 남겨 둠
    assert "JPEG/DSC_0005.JPG" in f and not any(x.endswith("DSC_0005.NEF") for x in f)


