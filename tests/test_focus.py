import numpy as np

from core.focus import af_raw_box, measure_box, oriented_point, sharpness, verdict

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
