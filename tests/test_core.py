"""exiftool 없이도 돌아가는 core 단위 테스트.  실행: pytest"""
from datetime import datetime, timedelta

from core.exif import fill_exif, parse_taken_at
from core.grouping import group_bursts
from core.models import Photo
from core.scanner import scan_folder


def test_scan_pairs_nef_and_jpeg(tmp_path):
    for name in ["DSC_0001.NEF", "DSC_0001.JPG", "DSC_0002.NEF",
                 "dsc_0003.jpg", "notes.txt", "._DSC_0001.NEF"]:
        (tmp_path / name).write_bytes(b"")
    photos = scan_folder(tmp_path)
    assert [(p.stem, p.kind) for p in photos] == [
        ("DSC_0001", "NEF+JPG"), ("DSC_0002", "NEF"), ("dsc_0003", "JPG")]


def test_parse_taken_at_subsec():
    assert parse_taken_at("2026:10:19 14:03:22", "45") == datetime(2026, 10, 19, 14, 3, 22, 450000)
    assert parse_taken_at("2026:10:19 14:03:22", None) == datetime(2026, 10, 19, 14, 3, 22)
    assert parse_taken_at(None, "45") is None
    assert parse_taken_at("0000:00:00 00:00:00", None) is None


def test_fill_exif_with_fake_runner(tmp_path):
    (tmp_path / "A.NEF").write_bytes(b"")
    photos = scan_folder(tmp_path)

    def fake(paths):
        return [{"SourceFile": paths[0], "DateTimeOriginal": "2026:01:02 03:04:05",
                 "SubSecTimeOriginal": 7, "ShutterCount": 1234}]

    fill_exif(photos, runner=fake)
    assert photos[0].taken_at == datetime(2026, 1, 2, 3, 4, 5, 700000)
    assert photos[0].shutter_count == 1234


def _photos(offsets):
    base = datetime(2026, 10, 19, 9, 0, 0)
    return [Photo(stem=f"P{i:03}", jpeg=None, nef=None,
                  taken_at=None if o is None else base + timedelta(seconds=o))
            for i, o in enumerate(offsets)]


def test_grouping_by_gap():
    # 0~0.3초 연사 4장 | 5초 뒤 단독 | 10초부터 연사 2장 | 시각 없는 사진
    photos = _photos([0, 0.1, 0.2, 0.3, 5, 10, 10.8, None])
    sizes = [len(b) for b in group_bursts(photos, max_gap=1.0)]
    assert sizes == [4, 1, 2, 1]


def test_grouping_gap_threshold():
    photos = _photos([0, 0.6, 1.2])
    assert [len(b) for b in group_bursts(photos, max_gap=0.5)] == [1, 1, 1]
    assert [len(b) for b in group_bursts(photos, max_gap=0.6)] == [3]


def test_fill_exif_korean_path_nfd(tmp_path):
    """exiftool이 한글 경로를 다른 유니코드 형태(NFD)로 돌려줘도 매칭돼야 한다."""
    import unicodedata
    folder = tmp_path / "탐조"
    folder.mkdir()
    (folder / "DSC_0001.JPG").write_bytes(b"")
    photos = scan_folder(folder)

    def fake(paths):
        return [{"SourceFile": unicodedata.normalize("NFD", paths[0]),
                 "DateTimeOriginal": "2026:01:02 03:04:05", "SubSecTimeOriginal": "12"}]

    fill_exif(photos, runner=fake)
    assert photos[0].taken_at is not None


def test_describe_exposure_and_time():
    from core.exif import describe
    d = describe({"ExposureTime": 0.004, "FNumber": 5.6, "ISO": 400,
                  "DateTimeOriginal": "2026:10:19 14:03:22", "SubSecTimeOriginal": "45",
                  "ShutterCount": 12345})
    assert (d["셔터"], d["조리개"], d["ISO"]) == ("1/250", "f/5.6", "ISO 400")
    assert d["촬영(Original)"] == "2026:10:19 14:03:22.45"
    assert d["기록(Digitized)"] == "-"
    assert describe({"ExposureTime": 2.5})["셔터"] == "2.5s"


def test_color_space_and_info_fields():
    from core.exif import color_space, describe
    assert color_space({"ColorSpace": "sRGB"}) == "sRGB"
    assert color_space({"ColorSpace": "Adobe RGB"}) == "Adobe RGB"
    assert color_space({"ColorSpace": "Uncalibrated", "InteropIndex": "R03 - DCF option file (Adobe RGB)"}) == "Adobe RGB"
    assert color_space({}) == "-"
    d = describe({"ExposureCompensation": "-1/3", "FocalLength": "300.0 mm", "FocusDistance": "26002 m",
                  "FocusMode": "AF-C", "AFAreaMode": "Wide (L)"})
    assert (d["노출 보정"], d["초점거리"], d["초점 거리"], d["AF"]) == ("-1/3 EV", "300mm", "∞", "AF-C / Wide (L)")
    assert describe({"ExposureCompensation": "+2/3"})["노출 보정"] == "+2/3 EV"


def test_auto_gap_finds_break_between_bursts_and_scenes():
    from core.grouping import auto_gap
    base = datetime(2026, 1, 1, 10, 0, 0)
    t, offsets = 0.0, []
    for scene in range(8):                    # 장면 8개, 각각 5연사(0.2초 간격), 장면 사이 20~60초
        for k in range(5):
            offsets.append(t)
            t += 0.2
        t += 20 + scene * 5
    photos = _photos(offsets)
    g = auto_gap(photos)
    assert 0.7 <= g <= 3.0
    assert [len(b) for b in group_bursts(photos, g)] == [5] * 8
    assert auto_gap(_photos([0, 1, 2])) == 1.0  # 사진이 너무 적으면 기본값


def test_auto_gap_handles_slow_panning_bursts():
    from core.grouping import auto_gap
    offsets, t = [], 0.0
    for scene in range(6):                    # 1/5초 패닝: 연사 간격 0.6초
        for k in range(4):
            offsets.append(t)
            t += 0.6
        t += 30
    g = auto_gap(_photos(offsets))
    assert g > 0.6 and [len(b) for b in group_bursts(_photos(offsets), g)] == [4] * 6


def test_auto_gap_small_folder_keeps_slow_burst_together():
    """사진이 적고 빠른 연사(0.2초)와 느린 연사(0.6초)가 섞여 있어도 느린 연사를 쪼개지 않음."""
    from core.grouping import auto_gap
    offsets = [0, 0.26, 60, 60.57, 61.18, 61.75, 62.34, 120, 120.21, 120.42, 120.63, 120.84]
    g = auto_gap(_photos(offsets))
    assert [len(b) for b in group_bursts(_photos(offsets), g)] == [2, 5, 5]
