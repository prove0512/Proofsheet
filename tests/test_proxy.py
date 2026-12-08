"""프록시 캐시 테스트: 가짜 NEF 안에 진짜 JPEG를 심어 두고 잘라내기."""
import os
import time
from datetime import datetime
from io import BytesIO

from PIL import Image

from core.models import Photo
from core.proxy import FULL, SMALL, ProxyStore, photo_uid, with_orientation


def jpeg_bytes(w, h):
    b = BytesIO()
    Image.new("RGB", (w, h), (200, 50, 50)).save(b, "JPEG")
    return b.getvalue()


def fake_nef(path, count, orientation=1):
    big, small = jpeg_bytes(300, 200), jpeg_bytes(60, 40)
    head = b"II*\x00" + b"\x00" * 996
    path.write_bytes(head + small + b"\x00" * 50 + big + b"\x00" * 20)
    meta = {"Model": "NIKON Z 6", "ShutterCount": count, "Orientation": orientation,
            "PreviewImageStart": 1000, "PreviewImageLength": len(small),
            "JpgFromRawStart": 1000 + len(small) + 50, "JpgFromRawLength": len(big)}
    return Photo(stem=path.stem, nef=path, meta=meta, taken_at=datetime(2026, 1, 1))


def test_cut_and_rotate(tmp_path):
    store = ProxyStore(tmp_path / "c")
    p = fake_nef(tmp_path / "DSC_0001.NEF", 100, orientation=6)
    full, small = store.build(p, FULL), store.build(p, SMALL)
    a, b = Image.open(full), Image.open(small)
    assert a.size == (300, 200) and b.size == (60, 40)
    assert a.getexif().get(0x0112) == 6                      # 회전 정보 들어감
    assert store.get(p, FULL) == full


def test_uid_survives_move_and_rename(tmp_path):
    store = ProxyStore(tmp_path / "c")
    p = fake_nef(tmp_path / "DSC_0001.NEF", 4242)
    store.build(p, FULL)
    other = tmp_path / "외장하드"
    other.mkdir()
    moved = fake_nef(other / "renamed.NEF", 4242)            # 다른 위치·이름, 같은 셔터카운트
    assert photo_uid(moved) == "NIKON Z 6#4242"
    assert store.get(moved, FULL) is not None


def test_broken_offsets_fall_back(tmp_path):
    store = ProxyStore(tmp_path / "c")
    p = fake_nef(tmp_path / "DSC_0001.NEF", 1)
    p.meta["JpgFromRawStart"] += 7                           # 위치가 틀어진 경우 → 깨진 JPEG 저장 안 함
    assert store.build(p, FULL) is None
    jpg = tmp_path / "DSC_0001.JPG"
    jpg.write_bytes(jpeg_bytes(80, 60))
    p.jpeg = jpg                                             # JPEG 파일이 있으면 그걸 복사
    assert Image.open(store.build(p, FULL)).size == (80, 60)


def test_with_orientation_noop():
    data = jpeg_bytes(10, 10)
    assert with_orientation(data, 1) == data and with_orientation(data, None) == data


def test_evict_oldest_first(tmp_path):
    store = ProxyStore(tmp_path / "c", limit_gb=0)
    photos = [fake_nef(tmp_path / f"DSC_{i:04}.NEF", i) for i in range(6)]
    paths = [store.build(p, FULL) for p in photos]
    size = paths[0].stat().st_size
    for i, path in enumerate(paths):                         # 0번이 가장 오래 전에 봄
        os.utime(path, (time.time() - 1000 + i, time.time() - 1000 + i))
    store.limit = size * 3
    store.evict(keep={paths[0]})
    left = [p.exists() for p in paths]
    assert left[0] is True                                   # keep 은 오래돼도 유지
    assert left[-1] is True and sum(left) <= 3
    assert store.usage()[0] == sum(left)
    assert store.clear() > 0 and store.usage() == (0, 0)
