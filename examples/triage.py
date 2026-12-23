"""Run a failing checkout through three local Chromium DOMs without a backend."""

from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from framework.ai.analyzer import FailureIntelligenceAnalyzer
from framework.ai.history import HistoricalFailureStore
from framework.execution.run_context import RunContext

BUTTON = '<button data-testid="checkout">Checkout</button>'
SCENARIOS = {
    "one match": BUTTON,
    "disabled": BUTTON.replace("<button", "<button disabled"),
    "two matches": BUTTON * 2,
}


def main() -> None:
    with TemporaryDirectory() as temp, sync_playwright() as playwright:
        root = Path(temp)
        analyzer = FailureIntelligenceAnalyzer(
            RunContext(run_id="demo", runs_root=root / "runs"),
            HistoricalFailureStore(history_path=root / "history.jsonl"),
        )
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            for scenario, html in SCENARIOS.items():
                page.set_content(html)
                report = analyzer.analyze_failure(
                    test_id=f"checkout::{scenario}",
                    error_message='TimeoutError: waiting for locator("#old-checkout")',
                    page=page,
                )
                audit = report.locator_audit
                if audit is None:
                    raise RuntimeError(f"Expected a suggestion for {scenario}")
                print(
                    f"{scenario:12}  {report.test_status}  "
                    f"{audit.suggested_locator}  {audit.approval_status}"
                )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
