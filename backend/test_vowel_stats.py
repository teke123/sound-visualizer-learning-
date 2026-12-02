"""元音统计服务：归一化分组统计性质、Bark 换算、置信椭圆几何与马氏距离。"""
import numpy as np
import pytest
from scipy.stats import chi2

from app.acoustics import vowel_stats


def speakers() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(7)
    return {
        "s1": rng.normal(loc=[500.0, 1500.0], scale=[40.0, 100.0], size=(12, 2)),
        "s2": rng.normal(loc=[350.0, 1100.0], scale=[30.0, 80.0], size=(15, 2)),
    }


def test_z_score_with_provided_statistics():
    out = vowel_stats.z_score([300.0, 500.0, 700.0], 500.0, 100.0)
    assert out == pytest.approx([-2.0, 0.0, 2.0])


def test_lobanov_zero_mean_unit_variance_per_speaker_and_formant():
    out = vowel_stats.lobanov(speakers())
    for values in out.values():
        assert values.mean(axis=0) == pytest.approx([0.0, 0.0], abs=1e-12)
        assert values.std(axis=0) == pytest.approx([1.0, 1.0], abs=1e-12)


def test_nearey1_zero_log_mean_per_speaker_and_formant():
    out = vowel_stats.nearey1(speakers())
    for values in out.values():
        assert values.mean(axis=0) == pytest.approx([0.0, 0.0], abs=1e-12)
    # 同一说话人内逐共振峰只做平移：归一化前后对数形状一致
    raw = np.log(speakers()["s1"])
    assert out["s1"] == pytest.approx(raw - raw.mean(axis=0))


def test_nearey2_zero_shared_log_mean_per_speaker():
    out = vowel_stats.nearey2(speakers())
    for values in out.values():
        assert values.mean() == pytest.approx(0.0, abs=1e-12)
    raw = np.log(speakers()["s2"])
    assert out["s2"] == pytest.approx(raw - raw.mean())


def test_bark_difference_matches_hz_to_bark():
    f1, f2, f3 = 500.0, 1500.0, 2500.0
    z1, z2, z3 = (vowel_stats.hz_to_bark(f) for f in (f1, f2, f3))
    assert vowel_stats.hz_to_bark(1000.0) == pytest.approx(8.527, abs=1e-3)
    d21, d32, d31 = vowel_stats.bark_difference(
        np.array([f1]), np.array([f2]), np.array([f3]))
    assert d21 == pytest.approx(z2 - z1)
    assert d32 == pytest.approx(z3 - z2)
    assert d31 == pytest.approx(z3 - z1)


def test_confidence_ellipse_requires_three_samples():
    assert vowel_stats.confidence_ellipse([0.0, 0.0], [[1.0, 0.0], [0.0, 1.0]], 2) is None
    assert vowel_stats.confidence_ellipse([0.0, 0.0], [[1.0, 0.0], [0.0, 1.0]], 3) is not None


def test_confidence_ellipse_vertices_on_chi2_radius():
    coverage = vowel_stats.ELLIPSE_COVERAGE
    scale = float(np.sqrt(chi2.ppf(coverage, df=2)))
    sigma = 0.7
    points = vowel_stats.confidence_ellipse(
        [1.0, -2.0], [[sigma ** 2, 0.0], [0.0, sigma ** 2]], 5, coverage=coverage)
    assert points.shape == (vowel_stats.ELLIPSE_POINTS, 2)
    radius = np.linalg.norm(points - [1.0, -2.0], axis=1)
    assert radius == pytest.approx(scale * sigma)


def test_confidence_ellipse_semiaxis_matches_covariance_eigenvalues():
    cov = [[4.0, 0.0], [0.0, 1.0]]
    points = vowel_stats.confidence_ellipse([0.0, 0.0], cov, 3)
    scale = float(np.sqrt(chi2.ppf(vowel_stats.ELLIPSE_COVERAGE, df=2)))
    assert np.abs(points[:, 0]).max() == pytest.approx(2.0 * scale)
    assert np.abs(points[:, 1]).max() == pytest.approx(1.0 * scale)


def test_confidence_ellipse_degenerate_covariance_does_not_raise():
    # 样本共线 → 协方差秩 1（半轴退化为 0）
    collinear = np.array([[1.0, 1.0], [2.0, 2.0], [3.0, 3.0], [4.0, 4.0]])
    cov = np.cov(collinear, rowvar=False)
    points = vowel_stats.confidence_ellipse(collinear.mean(axis=0), cov, len(collinear))
    assert np.isfinite(points).all()


def test_mahalanobis_distance_matches_scaled_euclidean_for_isotropic_covariance():
    point, mean, sigma = [2.0, 3.0], [0.0, 0.0], 0.5
    distance = vowel_stats.mahalanobis_distance(
        point, mean, [[sigma ** 2, 0.0], [0.0, sigma ** 2]])
    assert distance == pytest.approx(np.linalg.norm(np.subtract(point, mean)) / sigma)


def test_mahalanobis_distance_zero_at_mean():
    distance = vowel_stats.mahalanobis_distance([1.0, 2.0], [1.0, 2.0], [[1.0, 0.2], [0.2, 1.0]])
    assert distance == pytest.approx(0.0)
