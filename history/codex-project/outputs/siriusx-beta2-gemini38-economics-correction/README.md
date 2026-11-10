# Gemini 3.8 offline economics correction

Read `P2_ECONOMICS_CORRECTION_REPORT.md` and `status.json` first.

This is a separate correction profile; old executed builds and journals remain
intact. `accounting.py` records new native token-count operations at zero dollars
and reserves full uncached input plus output/thought budget for generation.
`economics_correction.py` uses equal output budgets in both counterfactuals and
requires original native count <=3,300 with no explicit cache reference. Core
planner semantics and all economic/size/latency/cap thresholds remain unchanged.

`BILLING_RECONCILIATION.json` provides an idempotent operation-backed adjustment
view, without deleting old entries or increasing spending headroom. Native
generation HTTP statuses 400/500 are documented nonbilled; unknown failures stay
fully held. There is no invoice reconciliation.

`corrected_cohort.py` creates the smaller synthetic draft. It has no native token
receipts. Never promote heuristic/TEST DATA counts to live proof. 30% and 40%
drafts pass modeled money floors, but all requested cases fail the retained
2,000-duplicate-token gate. No live confirmation/optimized launcher is enabled.
Do not replay the stopped previous calibration or call its error transient.

Offline tests need the existing pytest venv and these PYTHONPATH directories:
`work/beta2-crypto-deps`, this folder, `outputs/siriusx-beta2-gemini38-profile`,
`outputs/siriusx`, `outputs/siriusx-beta2`, `outputs/siriusx-beta`.

Run targeted tests with a new workspace `--basetemp`, then `build_report.py`.
No key is needed. No network provider calls, deployment or global controls change.
