import shutil
import subprocess

import pytest
from PIL import Image

from core.exif import find_exiftool
from core.metawrite import build_args, write_meta


def _exiftool():
    try:
        return find_exiftool()
    except RuntimeError:
        return None


def test_build_args_clears_then_sets():
    args = build_args(0, ["b", "a"], [])
    assert "-XMP-xmp:Rating=" in args
    i = args.index("-XMP-dc:Subject=")
    assert args[i + 1:i + 3] == ["-XMP-dc:Subject=a", "-XMP-dc:Subject=b"]


@pytest.mark.skipif(_exiftool() is None, reason="exiftool 없음")
def test_write_rating_and_tags_into_jpeg(tmp_path):
    f = tmp_path / "사진 1.jpg"
    Image.new("RGB", (32, 32), (200, 100, 50)).save(f)
    r = write_meta(3, ["르망", "night"], None, f)
    assert r.ok, r.error
    out = subprocess.run([_exiftool(), "-s3", "-XMP:Rating", "-XMP:Subject", str(f)],
                         capture_output=True, text=True, encoding="utf-8").stdout.split("\n")
    assert out[0] == "3" and "르망" in out[1]
    assert write_meta(0, [], None, f).ok                 # 지우기
    out = subprocess.run([_exiftool(), "-s3", "-XMP:Rating", str(f)], capture_output=True, text=True).stdout
    assert out.strip() == ""
