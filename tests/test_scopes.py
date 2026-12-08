"""스코프 계산 테스트: 결과를 알고 있는 색으로 확인."""
import numpy as np

from core.scopes import histogram, vectorscope, vectorscope_position, waveform


def solid(r, g, b, h=10, w=20):
    return np.full((h, w, 3), (r, g, b), dtype=np.uint8)


def test_histogram_counts_and_clipping():
    img = np.concatenate([solid(0, 0, 0), solid(255, 255, 255), solid(128, 128, 128)], axis=0)
    h = histogram(img)
    assert h.r[0] == 200 and h.r[255] == 200 and h.r[128] == 200
    assert h.luma[0] == 200 and h.luma[255] == 200
    assert abs(h.shadows_clipped - 1 / 3) < 1e-6 and abs(h.highlights_clipped - 1 / 3) < 1e-6


def test_vectorscope_gray_is_center_and_red_is_up_left():
    v = vectorscope(solid(128, 128, 128), size=256)
    ys, xs = np.nonzero(v)
    assert abs(xs.mean() - 128) <= 1 and abs(ys.mean() - 128) <= 1
    v = vectorscope(solid(255, 0, 0), size=256)
    ys, xs = np.nonzero(v)
    assert ys.mean() < 128 - 60 and xs.mean() < 128          # 빨강: 위쪽(+Cr), 약간 왼쪽(-Cb)
    x, y = vectorscope_position((1, 0, 0))
    assert abs(x - xs.mean()) < 2 and abs(y - ys.mean()) < 2  # 목표점과 실제 점이 일치


def test_waveform_left_dark_right_bright():
    img = np.concatenate([solid(0, 0, 0, w=50), solid(255, 255, 255, w=50)], axis=1)
    wf = waveform(img, width=100, height=101)
    assert wf.sum() == img.shape[0] * img.shape[1]
    assert wf[100, :50].sum() == 500 and wf[0, 50:].sum() == 500  # 왼쪽은 바닥(0%), 오른쪽은 꼭대기(100%)


def test_waveform_rgb_channels():
    img = solid(255, 0, 0, w=10)
    assert waveform(img, 10, 101, channel=0)[0].sum() == 100      # R 채널은 100%
    assert waveform(img, 10, 101, channel=1)[100].sum() == 100    # G 채널은 0%
