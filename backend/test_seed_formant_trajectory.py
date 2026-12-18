from app.acoustics.analysis import FormantResult
from seed import _sample_final_trajectory


def test_final_trajectory_skips_recording_without_voiced_segment():
    result = FormantResult(frames=[{"t": 0.1, "f1": 400.0, "f2": 1900.0}], vowel_segments=[])

    assert _sample_final_trajectory(result) == []

