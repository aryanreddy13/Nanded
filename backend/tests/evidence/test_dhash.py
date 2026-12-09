import numpy as np
import pytest

from app.evidence.dhash import dhash, hamming, is_near_duplicate


def scene(seed=0, h=120, w=160):
    rng = np.random.default_rng(seed)
    base = np.add.outer(np.linspace(0, 120, h), np.linspace(0, 100, w))
    blobs = rng.uniform(0, 120, size=(6, 8)).repeat(h // 6, 0).repeat(w // 8, 1)
    return np.clip(base + blobs, 0, 255)


def test_identical_images_distance_zero():
    a = scene()
    assert dhash(a) == dhash(a.copy()) and hamming(dhash(a), dhash(a)) == 0


def test_brightened_and_noisy_copy_is_near_duplicate():
    a = scene()
    b = np.clip(a * 1.1 + 8 + np.random.default_rng(1).normal(0, 2, a.shape), 0, 255)
    assert is_near_duplicate(dhash(a), dhash(b))


def test_resized_copy_is_near_duplicate():
    a = scene()
    small = a[::2, ::2]
    assert hamming(dhash(a), dhash(small)) <= 6


def test_different_scene_is_not_duplicate():
    assert not is_near_duplicate(dhash(scene(0)), dhash(scene(7)))


def test_rgb_input_and_64_bit_hash():
    rgb = np.stack([scene()] * 3, axis=-1)
    h = dhash(rgb)
    assert 0 <= h < 2 ** 64 and h == dhash(scene())


def test_tiny_or_empty_image_rejected():
    with pytest.raises(ValueError):
        dhash(np.zeros((0, 0)))
