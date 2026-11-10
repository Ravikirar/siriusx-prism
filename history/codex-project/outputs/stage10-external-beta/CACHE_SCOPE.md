# P2 cache scope — explicitly deferred

Only the qualified `gemini-3.8-flash` below-4,096-token, no-explicit-cache-reference profile is eligible for the current cache-ineligible optimization path. Other providers and models have no qualified cache-applicability evidence in this release. Their cache state remains `UNKNOWN`, and the planner selects `NO_OP`.

Qualifying another profile would require official capability evidence and a separate controlled count/accounting calibration. That is not a small offline fix and is outside Stage 10. No cache rule or optimizer threshold was changed.
