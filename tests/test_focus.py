import numpy as np

from core.focus import (af_raw_box, measure_box, oriented_point, point_box, sharpness, subject_sharpness,
                        verdict)

META = {"AFImageWidth": 6048, "AFImageHeight": 4024, "AFAreaXPosition": 1000, "AFAreaYPosition": 500,
        "AFAreaWidth": 200, "AFAreaHeight": 100}


def test_af_box_scales_to_jpeg():
    assert af_raw_box(META, 6048, 4024) == (900, 450, 200, 100)
    assert af_raw_box(META, 3024, 2012) == (450, 225, 100, 50)
    assert af_raw_box({}, 100, 100) is None


def test_measure_box_clamped():
    x, y, w, h = measure_box(META, 6048, 4024)
    assert w == h == 256 and x == 1000 - 128 and y == 500 - 128
    assert measure_box({}, 400, 300) == (72, 22, 256, 256)


def test_orientation():
    assert oriented_point(10, 20, 100, 50, 1) == (10, 20)
    assert oriented_point(10, 20, 100, 50, 6) == (30, 10)
    assert oriented_point(10, 20, 100, 50, 8) == (20, 90)


def test_sharpness_and_shake():
    rng = np.random.default_rng(0)
    sharp = rng.integers(0, 255, (128, 128)).astype(np.float32)
    blurred = (sharp + np.roll(sharp, 1, 1) + np.roll(sharp, 2, 1) + np.roll(sharp, 3, 1)) / 4
    s1, a1 = sharpness(sharp)
    s2, a2 = sharpness(blurred)
    assert s1 > s2 * 3 and a2 > a1 and a2 > 1.8
    assert verdict(s2, s1, a2)[1] == "shake" and verdict(s1, s1, a1)[1] == "best"


def _scene(seed=0, subject_blur=0, gain=1.0):
    """흐린 배경 + 가운데 선명한 피사체."""
    rng = np.random.default_rng(seed)
    bg = rng.integers(60, 140, (64, 96)).astype(np.float32)
    bg = np.kron(bg, np.ones((8, 8)))                           # 뭉툭한 배경 (512×768)
    for _ in range(3):
        bg = (bg + np.roll(bg, 3, 0) + np.roll(bg, 3, 1)) / 3
    subj = np.kron(rng.integers(0, 2, (24, 24)) * 200.0 + 20, np.ones((6, 6)))   # 체크무늬 피사체 144×144
    for _ in range(subject_blur):
        subj = (subj + np.roll(subj, 1, 0) + np.roll(subj, 1, 1) + np.roll(subj, -1, 0) + np.roll(subj, -1, 1)) / 5
    img = bg.copy()
    img[200:344, 300:444] = subj
    return np.clip(img * gain, 0, 255)


def test_subject_sharpness_ignores_background_and_exposure():
    sharp = subject_sharpness(_scene())
    soft = subject_sharpness(_scene(subject_blur=3))
    brighter = subject_sharpness(_scene(gain=1.25))
    other_bg = subject_sharpness(_scene(seed=5))
    assert sharp > soft * 1.5                      # 피사체가 흐려지면 확실히 떨어지고
    assert abs(brighter - sharp) / sharp < 0.15    # 노출이 달라도 비슷하고
    assert abs(other_bg - sharp) / sharp < 0.15    # 배경이 달라도 비슷


def test_point_box_only_for_point_modes():
    meta = dict(META, AFAreaMode="Single")
    x, y, w, h = point_box(meta, 6048, 4024)
    assert w == h == 670 and x <= 1000 <= x + w
    assert point_box(dict(META, AFAreaMode="Wide (L)"), 6048, 4024) is None
