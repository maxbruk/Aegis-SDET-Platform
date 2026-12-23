"""Probe the same locator a reviewer would paste into a test."""

import ast
from pathlib import Path

import pytest
from playwright.sync_api import Page

from framework.ai.analyzer import FailureIntelligenceAnalyzer
from framework.ai.history import HistoricalFailureStore
from framework.execution.run_context import RunContext


@pytest.mark.ui_mocked
@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<button>Checkout</button><button>Checkout later</button>", True),
        ('<button>Checkout</button><div role="button">Checkout</div>', False),
        ("<button disabled>Checkout</button>", False),
        ("<button hidden>Checkout</button>", False),
        ("<button data-testid='checkout-\"now\"'>Pay</button>", True),
        ("<button aria-label='Checkout \"now\"'>Pay</button>", True),
    ],
)
def test_review_uses_live_locator(
    mocked_page: Page, tmp_path: Path, html: str, expected: bool
) -> None:
    mocked_page.set_content(html)
    analyzer = FailureIntelligenceAnalyzer(
        RunContext(run_id="review", runs_root=tmp_path / "runs"),
        HistoricalFailureStore(history_path=tmp_path / "history.jsonl"),
    )
    report = analyzer.analyze_failure(
        test_id="test_checkout",
        error_message='TimeoutError: waiting for locator("#old-checkout")',
        page=mocked_page,
    )
    assert report.test_status == "failed"
    audit = report.locator_audit
    assert audit is not None and audit.suggested_locator
    ast.parse(audit.suggested_locator, mode="eval")
    assert audit.probe_passed is expected
    assert audit.approval_status == ("pending_human_approval" if expected else "rejected")
