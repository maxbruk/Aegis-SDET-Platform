"""Unit tests for the VisualDiffer regression engine."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from framework.quality.visual import VIEWPORT_PROFILES, VisualDiffer, VisualMetadata


def _make_image(path: Path, size: tuple[int, int] = (100, 100), color=(255, 255, 255)) -> Path:
    assert cv2.imwrite(str(path), np.full((size[1], size[0], 3), color[::-1], dtype=np.uint8))
    return path


@pytest.mark.unit
class TestVisualDiffer:
    """Covers identical, small diff, large diff, missing baseline, dimension mismatch, and boundary cases."""

    def test_identical_images_pass_with_zero_mismatch(self, tmp_path: Path) -> None:
        baseline = _make_image(tmp_path / "baseline.png")
        actual = _make_image(tmp_path / "actual.png")
        diff_out = tmp_path / "diff.png"

        result = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=baseline,
            diff_output_path=diff_out,
            mismatch_threshold_percent=1.0,
            metadata=VisualMetadata(browser="chromium", viewport="1280x800", dpr=1.0),
        )
        assert result.passed is True
        assert result.mismatch_percent == 0.0
        assert result.reason == "matched"
        assert not diff_out.exists()

    def test_small_pixel_difference_within_threshold_passes(self, tmp_path: Path) -> None:
        baseline = _make_image(tmp_path / "baseline.png", size=(100, 100))
        actual_img = np.full((100, 100, 3), 255, dtype=np.uint8)
        # Modify 50 pixels (0.5% of 10,000 pixels)
        actual_img[:5, :10] = 0
        actual = tmp_path / "actual.png"
        assert cv2.imwrite(str(actual), actual_img)
        diff_out = tmp_path / "diff.png"

        result = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=baseline,
            diff_output_path=diff_out,
            mismatch_threshold_percent=1.0,
        )
        assert result.passed is True
        assert pytest.approx(result.mismatch_percent, abs=0.05) == 0.5
        assert result.reason == "within_threshold"

    def test_large_pixel_difference_fails_and_writes_diff_and_side_by_side(
        self, tmp_path: Path
    ) -> None:
        baseline = _make_image(tmp_path / "baseline.png", size=(100, 100))
        actual_img = np.full((100, 100, 3), 255, dtype=np.uint8)
        # Modify 2500 pixels (25% of 10,000 pixels)
        actual_img[:50, :50] = 0
        actual = tmp_path / "actual.png"
        assert cv2.imwrite(str(actual), actual_img)
        diff_out = tmp_path / "artifacts" / "diff.png"

        result = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=baseline,
            diff_output_path=diff_out,
            mismatch_threshold_percent=1.0,
        )
        assert result.passed is False
        assert result.reason == "pixel_mismatch"
        assert pytest.approx(result.mismatch_percent, abs=0.1) == 25.0
        assert result.diff_output_path is not None and Path(result.diff_output_path).exists()
        assert result.side_by_side_path is not None and Path(result.side_by_side_path).exists()
        composite = cv2.imread(result.side_by_side_path)
        assert composite is not None
        assert composite.shape == (100, 316, 3)
        assert composite[0, 0].tolist() == [255, 255, 255]
        assert composite[0, 108].tolist() == [68, 68, 239]
        assert composite[99, 108].tolist() == [102, 102, 102]
        assert composite[0, 216].tolist() == [0, 0, 0]

    def test_luma_cutoff_and_alpha_are_consistent(self, tmp_path: Path) -> None:
        baseline = _make_image(tmp_path / "baseline.png", (5, 1), (0, 0, 0))
        actual = tmp_path / "actual.png"
        # BGR + alpha. Only gray 12 and red 40 round to a luma of at least 12.
        row = [[0, 0, 0, 0], [11, 11, 11, 255], [12, 12, 12, 255], [40, 0, 0, 255], [0, 0, 40, 255]]
        assert cv2.imwrite(str(actual), np.array([row], dtype=np.uint8))
        result = VisualDiffer.compare_images_detailed(actual, baseline, tmp_path / "diff.png")
        assert result.mismatch_percent == 40.0

    @pytest.mark.parametrize("payload", [b"", b"invalid image"])
    def test_unreadable_actual_never_replaces_baseline(
        self, tmp_path: Path, payload: bytes
    ) -> None:
        baseline = _make_image(tmp_path / "baseline.png")
        original = baseline.read_bytes()
        actual = tmp_path / "invalid.png"
        actual.write_bytes(payload)
        with pytest.raises(ValueError, match="Cannot decode screenshot"):
            VisualDiffer.compare_images_detailed(
                actual, baseline, tmp_path / "diff.png", update_baselines=True
            )
        assert baseline.read_bytes() == original

    def test_missing_baseline_fails_by_default_and_creates_only_on_explicit_update(
        self, tmp_path: Path
    ) -> None:
        actual = _make_image(tmp_path / "actual.png")
        missing_baseline = tmp_path / "baselines" / "missing.png"
        diff_out = tmp_path / "diff.png"

        res_default = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=missing_baseline,
            diff_output_path=diff_out,
            update_baselines=False,
        )
        assert res_default.passed is False
        assert res_default.reason == "baseline_missing"
        assert not missing_baseline.exists()

        res_update = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=missing_baseline,
            diff_output_path=diff_out,
            update_baselines=True,
        )
        assert res_update.passed is True
        assert res_update.reason == "baseline_created"
        assert missing_baseline.exists()

    def test_dimension_mismatch_fails_without_resizing(self, tmp_path: Path) -> None:
        baseline = _make_image(tmp_path / "baseline.png", size=(100, 100))
        actual = _make_image(tmp_path / "actual.png", size=(120, 100))
        diff_out = tmp_path / "diff.png"

        result = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=baseline,
            diff_output_path=diff_out,
            mismatch_threshold_percent=50.0,
        )
        assert result.passed is False
        assert result.reason == "dimension_mismatch"
        assert result.actual_size == (120, 100)
        assert result.baseline_size == (100, 100)

    def test_threshold_boundary_equality_passes_and_exceeding_fails(self, tmp_path: Path) -> None:
        baseline = _make_image(tmp_path / "baseline.png", size=(100, 100))
        actual_img = np.full((100, 100, 3), 255, dtype=np.uint8)
        # Modify exactly 100 pixels = 1.00%
        actual_img[:10, :10] = 0
        actual = tmp_path / "actual.png"
        assert cv2.imwrite(str(actual), actual_img)
        diff_out = tmp_path / "diff.png"

        pass_at_exact = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=baseline,
            diff_output_path=diff_out,
            mismatch_threshold_percent=1.0,
        )
        assert pass_at_exact.passed is True
        assert pass_at_exact.mismatch_percent == 1.0

        fail_below = VisualDiffer.compare_images_detailed(
            actual_path=actual,
            baseline_path=baseline,
            diff_output_path=diff_out,
            mismatch_threshold_percent=0.99,
        )
        assert fail_below.passed is False
        assert fail_below.reason == "pixel_mismatch"

    def test_viewport_profiles_define_desktop_tablet_mobile(self) -> None:
        assert set(VIEWPORT_PROFILES.keys()) == {"desktop", "tablet", "mobile"}
        assert VIEWPORT_PROFILES["tablet"].width == 768
