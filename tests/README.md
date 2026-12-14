# Tests

Run: `uv run --with pytest python -m pytest tests -q`

## Layout (by domain, not by revision date)

| File | Covers |
|---|---|
| `conftest.py` | Shared helpers: `run_app`/`base_state` (AppTest), chart/markdown extraction, frontier derivation from `data/vintage/*.json` |
| `test_analysis.py` | KPI/YoY like-for-like, ranking, colours, deflation and overview helpers (synthetic inputs) |
| `test_app_rendering.py` | AppTest rendering: pages, charts, KPI cards, layout, colours |
| `test_data_integrity.py` | Stored-data invariants: chained segments, published-total reconciliation, partition sums |
| `test_fetchers_workflows.py` | Datasets/MNB/deflators units, fetchers, `update_dataset` probe/gate/workflow logic |
| `test_geo_additivity.py` | Continents + residual = world, EU + non-EU = world, era-code regressions |
| `test_query_export.py` | Query page tables/downloads, export guards |
| `test_taxonomy_reference.py` | Product/service taxonomies, EU membership, partner transforms |
| `test_ui_state.py` | Period/frequency conversion, selection reconciliation, GDP availability |
| `test_ui_text.py` | User-facing text guards: titles, methodology, renames, no hardcoded years |

## Rule: tests must survive new data arriving

Never assert things that change naturally when KSH publishes new data:

- parquet row counts, latest period / frontier years, availability end dates
- specific trade/GDP values (they revise), base-quarter identity
- partner/category counts that can grow, segment end boundaries of the live segment

Instead assert invariants (additivity, contiguity, schema, relationships
between datasets) or derive expectations from the data/vintage records
(`latest_period()`, `recent_quarter_range()`, `latest_complete_year()` in
`conftest.py`). Synthetic fixture periods/values are fine. Deliberate
taxonomy tripwires (13 detailed service categories, 26 overview product
groups, 97 KN chapters) are asserted exactly once each; changing them is
a methodology decision, not a data update.
