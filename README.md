# AEGIS · Quality engineering for a live storefront

[![AEGIS CI](https://github.com/maxbruk/Aegis-SDET-Platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/maxbruk/Aegis-SDET-Platform/actions/workflows/ci.yml)  [Run the suite](#run-the-suite) · [Inspect a failure](framework/ai/analyzer.py) · [See the dashboards](#follow-a-run)

A checkout test times out. Did the selector change, did the API fail, or did the page render two checkout buttons? AEGIS combines browser traces, network events and previous failures to help a reviewer decide what to fix.

![Three Chromium probes of a checkout replacement. Only a single visible, enabled match goes to human review. All three tests remain failed.](docs/locator-review.svg)

## Try the diagnosis

With Python 3.12+ and [uv](https://docs.astral.sh/uv/) installed, run this from the repository root.

```sh
uv sync --frozen --extra dev
uv run playwright install chromium
uv run python examples/triage.py
```

The [demo](examples/triage.py) feeds a simulated locator timeout and three real Chromium DOMs to the same analyzer used by pytest. It runs locally without a database or model key. The first suggestion awaits review. The other two are rejected. AEGIS never edits the test or changes its result.

The [classifier](framework/ai/classifier.py) uses explicit rules. Its confidence scores are fixed by each rule. The [locator engine](framework/ai/locator_healer.py) ranks candidates by shared tokens, then checks the proposed lookup in Playwright. [History](framework/ai/history.py) groups similar failures using normalized error text and token overlap.

## Run the suite

| What to verify | Command after setup | Evidence |
| --- | --- | --- |
| Classification, contracts and isolation | `uv run pytest -m unit` | [Unit tests](tests/unit) |
| Ambiguous or disabled controls | `uv run pytest tests/ui/test_locator_review.py` | [Browser probes](tests/ui/test_locator_review.py) |
| Visual consistency and Web Vitals | `uv run pytest -m "visual or performance"` | [Baselines](reports/artifacts/visual_baselines) and [thresholds](tests/performance) |
| Accessibility, UI and network faults | `uv run pytest -m "a11y or ui_mocked or resilience" -n 2` | [Route fixtures](tests/support/mock_routes.py) |
| Reliability across runs | `uv run aegis reliability` | Local reports under `reports/reliability/` |

**Full stack** · Docker Compose builds the storefront, Go API, PostgreSQL 16, Prometheus, Grafana and a four-worker test runner. This includes live API, concurrency and end-to-end checks.

```sh
docker compose up --build --abort-on-container-exit --exit-code-from test-runner
docker compose down
```

To explore the running system, start the services separately. Open the [storefront](http://127.0.0.1:5173) and [Grafana](http://127.0.0.1:3001) while the stack is up. The sample accounts and anonymous Grafana access are for local development.

```sh
docker compose up -d --build --wait db backend storefront prometheus grafana
docker compose run --rm test-runner
docker compose down
```

## Follow a run

![Grafana dashboard showing test outcomes, execution time and failure categories](docs/screenshots/grafana_quality_dashboard.png)

[Pytest hooks](tests/conftest.py) share a run ID across workers. The [data manager](framework/data/manager.py) provisions isolated records and cleans them up after each test. On failure, look in `reports/runs/<run_id>/` for available traces, screenshots, network logs and diagnostic JSON. Treat raw traces and browser captures as sensitive.

| Investigation | Where to start |
| --- | --- |
| Two shoppers try to buy the same stock | [Concurrency scenarios](tests/concurrency) and [Go checkout](backend/main.go) |
| A page shifts after a release | [Visual differ](framework/quality/visual.py) and [comparison tests](tests/unit/test_visual_differ.py) |
| A modal loses its accessible label | [Accessibility tests](tests/a11y) and [auditor](framework/quality/accessibility.py) |
| A performance budget fails | [CDP collector](framework/telemetry/performance.py) and [Grafana dashboards](monitoring/grafana/dashboards) |

<details>
<summary>Inspect a visual regression, checkout and backend telemetry</summary>

The comparison reads left to right as baseline, highlighted differences and current screenshot. Missing baselines and changed dimensions fail by default. Only use `UPDATE_VISUAL_BASELINES=true` when intentionally reviewing new reference images.

![Three-panel pixel comparison with the differing region highlighted in red](docs/screenshots/visual_regression_diff.png)

[Live storefront](docs/screenshots/storefront_live.png) · [Checkout confirmation](docs/screenshots/checkout_acid_modal.png)

![Backend request, checkout and inventory telemetry in Grafana](docs/screenshots/grafana_sut_telemetry.png)

</details>

## Continuous integration

The [workflow](.github/workflows/ci.yml) checks the lockfile, Ruff, mypy, Go and the exported Python dependencies before browser tests. Pushes to the default branch also exercise the scheduled visual and performance suites. The daily schedule is 02:00 UTC. To reproduce the dependency check from a POSIX shell, run

```sh
uv export --frozen --no-hashes --no-emit-project -o /tmp/aegis-requirements.txt
uvx pip-audit --progress-spinner off -r /tmp/aegis-requirements.txt
```

[Max Bruk](https://github.com/maxbruk) · [MIT license](LICENSE) · [Storefront font licenses](frontend/fonts)
