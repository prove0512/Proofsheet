"""카드 → 날짜 폴더 가져오기 테스트."""
from datetime import date, datetime

from core.importer import plan_import, read_source, run_import, shoot_day

TIMES = {  # 파일 번호 → 촬영 시각
    1: "2025:06:14 21:00:00", 2: "2025:06:15 02:30:00",   # 밤샘: 새벽 2:30 → 14일 폴더
    3: "2025:06:15 05:00:00",                               # 15일 아침
    4: "2025:06:15 05:00:01",
}


def runner(paths):
    out = []
    for p in paths:
        n = int(p.rsplit("_", 1)[1][:4])
        out.append({"SourceFile": p, "DateTimeOriginal": TIMES[n], "Model": "NIKON Z 6",
                    "ShutterCount": 1000 + n})
    return out


def make_card(tmp_path):
    d = tmp_path / "card" / "DCIM" / "100NIKON"
    d.mkdir(parents=True)
    for n in TIMES:
        (d / f"DSC_{n:04}.NEF").write_bytes(b"N" * (100 + n))
        (d / f"DSC_{n:04}.JPG").write_bytes(b"J" * (50 + n))
    (d / "._DSC_0001.NEF").write_bytes(b"junk")
    return tmp_path / "card"


def tree(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def test_shoot_day_cutoff():
    assert shoot_day(datetime(2025, 6, 15, 3, 59)) == date(2025, 6, 14)
    assert shoot_day(datetime(2025, 6, 15, 4, 0)) == date(2025, 6, 15)
    assert shoot_day(datetime(2025, 6, 15, 3, 59), day_start_hour=0) == date(2025, 6, 15)


def test_import_into_day_folders_and_skip_on_reimport(tmp_path):
    card = make_card(tmp_path)
    hdd = tmp_path / "hdd"
    photos = read_source(card, runner=runner)
    plan = plan_import(card, hdd, photos, folder_names={date(2025, 6, 14): "25-06-14 르망"})
    assert [(d.folder_name, d.photos) for d in plan.days] == [("25-06-14 르망", 2), ("25-06-15", 2)]
    assert plan.total_files == 8
    before = tree(card)
    copied, problems = run_import(plan)
    assert copied == 8 and problems == []
    assert tree(hdd) == ["25-06-14 르망/DSC_0001.JPG", "25-06-14 르망/DSC_0001.NEF",
                         "25-06-14 르망/DSC_0002.JPG", "25-06-14 르망/DSC_0002.NEF",
                         "25-06-15/DSC_0003.JPG", "25-06-15/DSC_0003.NEF",
                         "25-06-15/DSC_0004.JPG", "25-06-15/DSC_0004.NEF"]
    assert tree(card) == before                                # 카드는 그대로

    # 같은 카드를 다시 가져오면 전부 건너뜀
    again = plan_import(card, hdd, photos, folder_names={date(2025, 6, 14): "25-06-14 르망"})
    assert again.total_files == 0 and sum(d.skipped for d in again.days) == 8


def test_skip_even_after_organize(tmp_path):
    card = make_card(tmp_path)
    hdd = tmp_path / "hdd"
    photos = read_source(card, runner=runner)
    run_import(plan_import(card, hdd, photos))
    day = hdd / "25-06-15"
    (day / "RAW" / "Pass").mkdir(parents=True)
    (day / "DSC_0003.NEF").rename(day / "RAW" / "Pass" / "DSC_0003.NEF")   # 셀렉 후 정리된 상태
    again = plan_import(card, hdd, photos)
    assert again.total_files == 0


def test_name_clash_renames_pair(tmp_path):
    card = make_card(tmp_path)
    hdd = tmp_path / "hdd"
    day = hdd / "25-06-15"
    day.mkdir(parents=True)
    (day / "DSC_0003.NEF").write_bytes(b"other camera, other photo")    # 같은 이름, 다른 사진
    photos = read_source(card, runner=runner)
    plan = plan_import(card, hdd, photos)
    d15 = plan.days[1]
    assert d15.renamed == 1
    run_import(plan)
    names = sorted(p.name for p in day.iterdir())
    assert "DSC_0003_2.NEF" in names and "DSC_0003_2.JPG" in names     # 짝이 같이 바뀜
    assert (day / "DSC_0003.NEF").read_bytes() == b"other camera, other photo"


def test_partial_pair_copies_only_missing(tmp_path):
    card = make_card(tmp_path)
    hdd = tmp_path / "hdd"
    photos = read_source(card, runner=runner)
    run_import(plan_import(card, hdd, photos))
    (hdd / "25-06-15" / "DSC_0004.JPG").unlink()
    plan = plan_import(card, hdd, photos)
    assert [t.dst.name for d in plan.days for t in d.tasks] == ["DSC_0004.JPG"]


def test_cancel_leaves_no_partial_files(tmp_path):
    card = make_card(tmp_path)
    hdd = tmp_path / "hdd"
    plan = plan_import(card, hdd, read_source(card, runner=runner))
    calls = {"n": 0}
    def cancelled():
        calls["n"] += 1
        return calls["n"] > 3
    copied, problems = run_import(plan, cancelled=cancelled)
    assert copied == 3 and problems == ["사용자가 취소함"]
    assert not [p for p in hdd.rglob("*") if p.name.endswith(".part")]


def test_reimport_finds_folder_with_event_name(tmp_path):
    card = make_card(tmp_path)
    hdd = tmp_path / "hdd"
    photos = read_source(card, runner=runner)
    run_import(plan_import(card, hdd, photos, folder_names={date(2025, 6, 14): "25-06-14 르망"}))
    again = plan_import(card, hdd, photos)          # 이름을 다시 안 적어도
    assert again.days[0].folder_name == "25-06-14 르망"
    assert again.total_files == 0


def test_videos_are_copied_whole(tmp_path):
    import os
    from datetime import datetime
    from core.importer import plan_import, read_source, run_import
    card = tmp_path / "card" / "DCIM" / "100NIKON"
    card.mkdir(parents=True)
    v = card / "DSC_0010.MOV"
    v.write_bytes(b"x" * 1000)
    t = datetime(2026, 12, 1, 15, 0).timestamp()
    os.utime(v, (t, t))
    items = read_source(tmp_path / "card", runner=lambda paths: [])
    assert len(items) == 1 and items[0].video == v
    plan = plan_import(tmp_path / "card", tmp_path / "hdd", items)
    assert plan.days[0].videos == 1 and plan.days[0].photos == 0
    copied, problems = run_import(plan)
    assert copied == 1 and not problems
    assert (tmp_path / "hdd" / "26-12-01" / "DSC_0010.MOV").stat().st_size == 1000
