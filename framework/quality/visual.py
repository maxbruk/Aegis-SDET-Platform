"""Visual regression comparison engine with strict baseline and dimension checks."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from framework.config.settings import settings


@dataclass(frozen=True, slots=True)
class ViewportProfile:
    """Standardized viewport profile for visual regression snapshots."""

    name: str
    width: int
    height: int
    device_scale_factor: float = 1.0


VIEWPORT_PROFILES: dict[str, ViewportProfile] = {
    "desktop": ViewportProfile(name="desktop", width=1280, height=800, device_scale_factor=1.0),
    "tablet": ViewportProfile(name="tablet", width=768, height=1024, device_scale_factor=1.0),
    "mobile": ViewportProfile(name="mobile", width=375, height=812, device_scale_factor=1.0),
}


@dataclass(frozen=True, slots=True)
class VisualMetadata:
    """Context metadata attached to a visual comparison snapshot."""

    browser: str = "chromium"
    viewport: str = "1280x800"
    dpr: float = 1.0
    locale: str = "en-US"


@dataclass(slots=True)
class VisualComparisonResult:
    """Detailed outcome of a pixel-level visual regression comparison."""

    passed: bool
    mismatch_percent: float
    reason: str
    baseline_path: str
    actual_path: str
    diff_output_path: str | None = None
    side_by_side_path: str | None = None
    actual_size: tuple[int, int] | None = None
    baseline_size: tuple[int, int] | None = None
    metadata: VisualMetadata | None = None


Pixels = NDArray[np.uint8]


def _load_image(path: str | Path) -> Pixels:
    """Read color channels without rotating or resizing the screenshot."""
    data = np.frombuffer(Path(path).read_bytes(), dtype=np.uint8)
    if data.size:
        image = cv2.imdecode(data, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        if image is not None:
            return np.asarray(image, dtype=np.uint8)
    raise ValueError(f"Cannot decode screenshot: {path}")


def _write_image(path: Path, pixels: Pixels) -> None:
    ok, encoded = cv2.imencode(path.suffix, pixels)
    if not ok:
        raise OSError(f"Cannot encode screenshot: {path}")
    path.write_bytes(encoded.tobytes())


def _size(image: Pixels) -> tuple[int, int]:
    return image.shape[1], image.shape[0]


def _difference_mask(actual: Pixels, baseline: Pixels) -> NDArray[np.bool_]:
    # Preserve the previous 16-bit fixed-point RGB luma rounding at the cutoff.
    # OpenCV decodes in BGR order. The same mask drives the score and the overlay.
    delta = cv2.absdiff(actual, baseline)
    weights = np.array([7471, 38470, 19595], dtype=np.uint32)
    return np.greater_equal(delta @ weights + 32768, 12 << 16)


class VisualDiffer:
    """Performs strict pixel-level screenshot comparisons without silent masking."""

    @staticmethod
    def update_baseline(actual_path: str | Path, baseline_path: str | Path) -> Path:
        """Explicitly copy an actual screenshot into the golden baseline location."""
        target = Path(baseline_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_image(target, _load_image(actual_path))
        return target

    @staticmethod
    def _build_side_by_side(baseline: Pixels, highlighted: Pixels, actual: Pixels) -> Pixels:
        """Compose baseline, highlighted diff, and actual images horizontally."""
        gap = np.full((baseline.shape[0], 8, 3), (59, 41, 30), dtype=np.uint8)
        return np.concatenate((baseline, gap, highlighted, gap, actual), axis=1)

    @classmethod
    def compare_images_detailed(
        cls,
        actual_path: str | Path,
        baseline_path: str | Path,
        diff_output_path: str | Path,
        mismatch_threshold_percent: float = 1.0,
        update_baselines: bool | None = None,
        metadata: VisualMetadata | None = None,
    ) -> VisualComparisonResult:
        """Compare actual screenshot to golden baseline and generate diff artifacts on failure."""
        actual_str = str(actual_path)
        baseline_str = str(baseline_path)
        diff_str = str(diff_output_path)
        should_update = (
            settings.UPDATE_VISUAL_BASELINES if update_baselines is None else update_baselines
        )

        if not os.path.exists(baseline_str):
            if should_update:
                cls.update_baseline(actual_str, baseline_str)
                size = _size(_load_image(actual_str))
                return VisualComparisonResult(
                    passed=True,
                    mismatch_percent=0.0,
                    reason="baseline_created",
                    baseline_path=baseline_str,
                    actual_path=actual_str,
                    actual_size=size,
                    baseline_size=size,
                    metadata=metadata,
                )
            return VisualComparisonResult(
                passed=False,
                mismatch_percent=100.0,
                reason="baseline_missing",
                baseline_path=baseline_str,
                actual_path=actual_str,
                metadata=metadata,
            )

        img_actual = _load_image(actual_str)
        img_baseline = _load_image(baseline_str)

        if _size(img_actual) != _size(img_baseline):
            if should_update:
                cls.update_baseline(actual_str, baseline_str)
                return VisualComparisonResult(
                    passed=True,
                    mismatch_percent=0.0,
                    reason="baseline_updated",
                    baseline_path=baseline_str,
                    actual_path=actual_str,
                    actual_size=_size(img_actual),
                    baseline_size=_size(img_actual),
                    metadata=metadata,
                )
            return VisualComparisonResult(
                passed=False,
                mismatch_percent=100.0,
                reason="dimension_mismatch",
                baseline_path=baseline_str,
                actual_path=actual_str,
                actual_size=_size(img_actual),
                baseline_size=_size(img_baseline),
                metadata=metadata,
            )

        if np.array_equal(img_actual, img_baseline):
            return VisualComparisonResult(
                passed=True,
                mismatch_percent=0.0,
                reason="matched",
                baseline_path=baseline_str,
                actual_path=actual_str,
                actual_size=_size(img_actual),
                baseline_size=_size(img_baseline),
                metadata=metadata,
            )

        mask = _difference_mask(img_actual, img_baseline)
        mismatch_percent = (np.count_nonzero(mask) / mask.size) * 100.0

        if mismatch_percent > mismatch_threshold_percent:
            if should_update:
                cls.update_baseline(actual_str, baseline_str)
                return VisualComparisonResult(
                    passed=True,
                    mismatch_percent=0.0,
                    reason="baseline_updated",
                    baseline_path=baseline_str,
                    actual_path=actual_str,
                    actual_size=_size(img_actual),
                    baseline_size=_size(img_actual),
                    metadata=metadata,
                )

            diff_target = Path(diff_str)
            diff_target.parent.mkdir(parents=True, exist_ok=True)
            highlighted = (img_baseline * 0.4).astype(np.uint8)
            highlighted[mask] = (68, 68, 239)
            _write_image(diff_target, highlighted)

            side_by_side_target = diff_target.with_name(f"{diff_target.stem}_side_by_side.png")
            composite = cls._build_side_by_side(img_baseline, highlighted, img_actual)
            _write_image(side_by_side_target, composite)

            return VisualComparisonResult(
                passed=False,
                mismatch_percent=mismatch_percent,
                reason="pixel_mismatch",
                baseline_path=baseline_str,
                actual_path=actual_str,
                diff_output_path=str(diff_target),
                side_by_side_path=str(side_by_side_target),
                actual_size=_size(img_actual),
                baseline_size=_size(img_baseline),
                metadata=metadata,
            )

        return VisualComparisonResult(
            passed=True,
            mismatch_percent=mismatch_percent,
            reason="within_threshold",
            baseline_path=baseline_str,
            actual_path=actual_str,
            actual_size=_size(img_actual),
            baseline_size=_size(img_baseline),
            metadata=metadata,
        )

    @classmethod
    def compare_images(
        cls,
        actual_path: str,
        baseline_path: str,
        diff_output_path: str,
        mismatch_threshold_percent: float = 1.0,
        update_baselines: bool | None = None,
    ) -> tuple[bool, float]:
        """Compare actual image to baseline and return (passed, mismatch_percent)."""
        result = cls.compare_images_detailed(
            actual_path=actual_path,
            baseline_path=baseline_path,
            diff_output_path=diff_output_path,
            mismatch_threshold_percent=mismatch_threshold_percent,
            update_baselines=update_baselines,
        )
        return result.passed, result.mismatch_percent
