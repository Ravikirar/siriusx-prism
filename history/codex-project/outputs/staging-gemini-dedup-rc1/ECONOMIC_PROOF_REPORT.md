# SiriusX Prism — Gemini deterministic deduplication study

Only the external synthetic adapter uses DEDUPLICATE. Frozen RC1 and its normal gateway remain unchanged.

Provider gross savings are verified arithmetic from native usage at configured **uncached** prices. They are not invoice savings or proof of cache misses. Missing cached usage remains null. Infrastructure and net savings are MODELLED, not observed dollars. No marketing or production claim.

| Run metadata | Value |
|---|---|
| status | COMPLETE |
| stop_reason | NONE |
| passing_pairs | 9 |
| planned_pairs | 9 |
| new_attempts | 36 |
| cumulative_attempts | 145 |
| cumulative_charged_or_reserved_usd | 0.20914973 |
| spend_cap_usd | 1.00 |
| attempt_limit | 145 |
| cache_economics | UNVERIFIED |
| production_optimization_enabled | False |
| semantic_compression_enabled | False |
| model_routing_enabled | False |
| automatic_retries | 0 |

## All passing pairs

| Case | Input before | Input after | Removed % | Provider before USD | Provider after USD | Gross USD | Gross % | Execution USD (modelled) | Net USD at $0/s (modelled) | Quality |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| SMALL_10 | 7046 | 6366 | 9.650865739426625035481124042 | 0.001835 | 0.001665 | 0.000170 | 9.264305177111716621253405995 | 0.00000620 | 0.000163800000000000 | PASS |
| SMALL_25 | 6967 | 5287 | 24.11367877135065307880005741 | 0.00181525 | 0.00139525 | 0.00042000 | 23.13730891061837212505164578 | 0.00000330 | 0.00041670 | PASS |
| SMALL_40 | 6964 | 4276 | 38.59850660539919586444572085 | 0.0018145 | 0.0011425 | 0.0006720 | 37.03499586662992559933866079 | 0.00000620 | 0.00066580 | PASS |
| MEDIUM_10 | 27447 | 24727 | 9.910008379786497613582540897 | 0.00693525 | 0.00625525 | 0.00068000 | 9.804981795897768645686889442 | 0.00000620 | 0.0006738000000000 | PASS |
| MEDIUM_25 | 27125 | 20405 | 24.77419354838709677419354839 | 0.00685475 | 0.00517475 | 0.00168000 | 24.50855246362011743681388818 | 0.00000620 | 0.0016738000000000 | PASS |
| MEDIUM_40 | 27125 | 16373 | 39.63870967741935483870967742 | 0.00685475 | 0.00416675 | 0.00268800 | 39.21368394179218789890222109 | 0.00000910 | 0.00267890 | PASS |
| LARGE_10 | 67448 | 60728 | 9.963230933459850551535998102 | 0.0169355 | 0.0152555 | 0.0016800 | 9.919990552389950104809423991 | 0.00000910 | 0.0016709000000000 | PASS |
| LARGE_25 | 65843 | 49443 | 24.90773506674969245022249897 | 0.01653425 | 0.01243425 | 0.00410000 | 24.79701226242496635771202201 | 0.00000910 | 0.00409090000000000 | PASS |
| LARGE_40 | 68249 | 41049 | 39.85406379580653196383829800 | 0.01713575 | 0.01033575 | 0.00680000 | 39.68311862626380520257356696 | 0.00000910 | 0.00679090 | PASS |

## Best measured representative

| Metric | Value |
|---|---|
| case | LARGE_40 |
| strategy | DEDUPLICATE |
| quality | PASS |
| original_input_tokens | 68249 |
| forwarded_input_tokens | 41049 |
| tokens_removed | 27200 |
| token_reduction_percent | 39.85406379580653196383829800 |
| baseline_provider_cost_usd | 0.01713575 |
| optimized_provider_cost_usd | 0.01033575 |
| provider_gross_saving_usd | 0.00680000 |
| provider_gross_saving_percent | 39.68311862626380520257356696 |
| provider_gross_saving_status | VERIFIED_USAGE_AT_CONFIGURED_UNCACHED_RATES_NOT_INVOICE |
| execution_cost_usd | 0.00000910 |
| execution_cost_status | MODELLED_REFERENCE_WARM_MARGINAL |
| net_saving_status | MODELLED_NOT_OBSERVED |
| billing_reconciliation | UNVERIFIED |
| cache_economics | UNVERIFIED |
| cache_control | UNIQUE_NONCE_EARLY_PREFIX_DIVERGENCE_MITIGATION_NOT_PROOF |
| baseline_cached_input_tokens | None |
| optimized_cached_input_tokens | None |
| baseline_output_tokens | 49 |
| optimized_output_tokens | 49 |
| baseline_thoughts_tokens | None |
| optimized_thoughts_tokens | None |
| baseline_total_tokens | 68298 |
| optimized_total_tokens | 41098 |
| model_id | gemini-3.1-flash-lite |
| baseline_ttft_ms | 2324.5479949982837 |
| optimized_ttft_ms | 2438.84375399648 |
| baseline_latency_ms | 2921.5951709993533 |
| optimized_latency_ms | 2670.0919159993646 |
| total_latency_difference_including_pipeline_ms | -89.1976290004095 |
| ttft_difference_including_pipeline_ms | 276.6013849977755 |
| pipeline_wall_ms | 162.3056259995792 |
| pipeline_cpu_ms | 162.26899099999946 |
| transform_wall_ms | 17.839842999819666 |
| transform_cpu_ms | 17.83922499999946 |
| gateway_preparation_ms | 85.77900999807753 |
| reference_billable_compute_seconds | 0.3 |
| break_even_execution_cost_usd_at_zero_latency_valuation | 0.00680000 |
| break_even_execution_seconds_at_zero_latency_valuation | 234.4689655172413793103448276 |
| break_even_latency_usd_per_added_second | None |
| break_even_latency_status | NO_POSITIVE_ADDED_LATENCY_IN_THIS_PAIR |

### Latency valuation sensitivity

| USD per added second | Penalty USD | Modelled net USD | Modelled net % |
|---|---:|---:|---:|
| 0 | 0 | 0.00679090 | 39.63001327633748158090541704 |
| 0.001 | 0.000 | 0.00679090 | 39.63001327633748158090541704 |
| 0.01 | 0.00 | 0.00679090 | 39.63001327633748158090541704 |
| 0.10 | 0.00 | 0.00679090 | 39.63001327633748158090541704 |

### Optimizer benchmark, provider generation excluded

| Metric | Value |
|---|---|
| samples | 31 |
| wall_median_ms | 19.007725997653324 |
| wall_p95_ms | 24.853033006365877 |
| cpu_median_ms | 18.965807000000723 |
| cpu_p95_ms | 24.813434999998663 |
| peak_incremental_python_allocations_bytes | 2195329 |
| memory_measurement | TRACEMALLOC_NOT_RSS |
| context_units_inspected | 800 |
| bytes_processed | 223322 |
| input_tokens_estimated | 47465 |
| tokenizer_exact | False |
| tokenizer_confidence | 0.2 |

### Integrity checks

| Check | Status |
|---|---|
| numeric_integrity | PASS |
| negation_integrity | PASS |
| constraint_integrity | PASS |
| tool_chain_integrity | PASS |
| structured_output_integrity | PASS |
| protected_fact_integrity | PASS |
| provenance_integrity | PASS |
| stable_prefix_integrity | PASS |

## Method and limits

Each case has a fresh 128-bit diagnostic nonce at the start of its system prefix and inside its synthetic units. Both members of a pair retain the same nonce and protected system/tools/history. The first duplicate follows the first evidence unit, so removal causes early prefix divergence. No explicit cache object is created. This mitigates reuse; without native cache metadata it does not prove that every implicit hit was prevented. A positive returned cached-token count stops the study rather than being silently ignored. CACHE ECONOMICS: UNVERIFIED FOR GEMINI IN CURRENT TEST CONFIGURATION. [Google caching documentation](https://ai.google.dev/gemini-api/docs/generate-content/caching).

Reference infrastructure is warm marginal Cloud Run request-based active pricing in us-central1, checked 2026-09-27: 1 vCPU × $0.000024/s plus 2 GiB × $0.0000025/s = $0.000029/s ($0.1044/hour). Modelled execution cost = ceil((local preparation + gateway preparation) / 100 ms) × 100 ms × $0.000029/s + $0.0000004 request fee. Minimum charged interval is 100 ms. The full reference allocation is charged, not just sampled CPU. It excludes provider waiting/generation, cold starts, idle standing capacity, network and account-specific tax/discounts. It is not this local machine's invoice or a complete hosted gateway TCO. [Official Cloud Run pricing](https://cloud.google.com/run/pricing).

Gross = native baseline usage × configured prices − native optimized usage × configured prices. Net(sensitivity) = gross − modelled execution cost − max(0, measured pair latency difference including preparation) × valuation. The $0, $0.001, $0.01 and $0.10 per added second values are policy sensitivity scenarios, not measured human valuations. Sequential pair latency contains provider variance; break-even valuation is conditional on that observation. Provider rates are $0.25 input and $1.50 output including thoughts per million, independently of this key's unknown billing tier. [Official Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing).

Quality requires exact preservation of the distinct full evidence units, source attribution, system instructions, tool definitions, valid tool history, numbers, negations, constraints and schema. The frozen evaluator checks canonical idempotent sets, and live structured output must exactly match all expected fields. This is a narrow synthetic proof, not a general equivalence guarantee. All nine cases are locally benchmarked with 31 repeats and a separate tracemalloc run. Memory is incremental Python allocations, not RSS. Approximate corpus sizes are estimated before dispatch; actual Gemini counts are reported without normalization.

Staging planner policy: $0.000001 minimum saving, 0% minimum percentage and 1,000 ms transform ceiling. These explicitly separate experiment settings permit small measurements; frozen production defaults are not altered. Only DEDUPLICATE is a candidate. Modelled negative latency scenarios are reported, not selected for production.

Existing calibration and failed reservations remain retained. Count preflights each retain $0.001 pending billing evidence. Completed/stopped journals are not replayable. No raw prompt, response, API key or header is persisted.

## Independent verification

69 final checks passed; 0 failed. All 214 external Windows tests passed, plus 33 new study tests in network-disabled Linux. Frozen source/release inventory and image identity are unchanged. See `run/final-verification.json`.

## Resource measurements for every case

| Case | Transform wall ms | Transform CPU ms | Wall median / P95 ms | CPU median / P95 ms | Peak Python allocation bytes | Units inspected | Bytes processed |
|---|---:|---:|---|---|---:|---:|---:|
| SMALL_10 | 5.196 | 5.196 | 4.285 / 8.628 | 4.286 / 8.627 | 376455 | 80 | 23882 |
| SMALL_25 | 6.882 | 6.881 | 5.107 / 9.654 | 5.104 / 9.665 | 321360 | 80 | 23882 |
| SMALL_40 | 12.804 | 12.804 | 4.625 / 13.826 | 4.623 / 13.830 | 271716 | 80 | 23882 |
| MEDIUM_10 | 9.819 | 9.816 | 11.104 / 22.322 | 11.103 / 22.324 | 1344488 | 320 | 90362 |
| MEDIUM_25 | 10.128 | 10.130 | 9.670 / 23.463 | 9.667 / 22.637 | 1130241 | 320 | 90362 |
| MEDIUM_40 | 34.020 | 34.021 | 10.899 / 26.609 | 10.860 / 26.609 | 917277 | 320 | 90362 |
| LARGE_10 | 20.597 | 20.599 | 25.192 / 54.065 | 25.192 / 54.038 | 3257976 | 800 | 223322 |
| LARGE_25 | 22.548 | 22.547 | 20.231 / 23.524 | 20.231 / 23.526 | 2729521 | 800 | 223322 |
| LARGE_40 | 17.840 | 17.839 | 19.008 / 24.853 | 18.966 / 24.813 | 2195329 | 800 | 223322 |

## Completion-latency sensitivity for every case

Modelled net USD at each stated valuation. Negative values remain negative; they would not qualify under that customer valuation. Observed differences are sequential-pair measurements, not causal estimates of optimizer latency.

| Case | Added completion ms, signed | Net at $0/s | Net at $0.001/s | Net at $0.01/s | Net at $0.10/s | Break-even USD per added completion second |
|---|---:|---:|---:|---:|---:|---|
| SMALL_10 | 853.758188008214333 | 0.000163800000000000 | -0.000689958188008214333 | -0.00837378188008214333 | -0.08521201880082143330 | 0.0001918576035939862842703383828 |
| SMALL_25 | -11012.292041996261 | 0.00041670 | 0.00041670 | 0.00041670 | 0.00041670 | No positive completion delay in this pair |
| SMALL_40 | -2396.22922499256655 | 0.00066580 | 0.00066580 | 0.00066580 | 0.00066580 | No positive completion delay in this pair |
| MEDIUM_10 | 2690.5566679924954 | 0.0006738000000000 | -0.0020167566679924954 | -0.026231766679924954 | -0.268381866799249540 | 0.0002504314471483487772569261857 |
| MEDIUM_25 | 64.9477070037392 | 0.0016738000000000 | 0.0016088522929962608 | 0.001024322929962608 | -0.004820970700373920 | 0.02577150260137182668316451058 |
| MEDIUM_40 | -1100.05783499946103 | 0.00267890 | 0.00267890 | 0.00267890 | 0.00267890 | No positive completion delay in this pair |
| LARGE_10 | 2496.1700789936001 | 0.0016709000000000 | -0.0008252700789936001 | -0.023290800789936001 | -0.247946107899360010 | 0.0006693854774005100956571539469 |
| LARGE_25 | 1512.85330099926783 | 0.00409090000000000 | 0.00257804669900073217 | -0.0110376330099926783 | -0.1471944300999267830 | 0.002704095629958228089755403532 |
| LARGE_40 | -89.1976290004095 | 0.00679090 | 0.00679090 | 0.00679090 | 0.00679090 | No positive completion delay in this pair |

## Alternative: first-token latency valuation

For streaming customers who value first-visible-token delay, apply the same policy scenarios to TTFT instead of completion time. These are alternative penalty dimensions; do not charge both by default. The best gross-saving pair had a +276.601 ms TTFT change despite a -89.198 ms completion change. Consequently a positive completion-based result does not prove a positive result for every first-token valuation.

| Case | TTFT change ms, signed | Net at $0/s | Net at $0.001/s | Net at $0.01/s | Net at $0.10/s | Break-even USD per added TTFT second |
|---|---:|---:|---:|---:|---:|---|
| SMALL_10 | 591.194458007521333 | 0.000163800000000000 | -0.000427394458007521333 | -0.00574814458007521333 | -0.05895564580075213330 | 0.0002770661967164720831524640356 |
| SMALL_25 | -11291.721916997631 | 0.00041670 | 0.00041670 | 0.00041670 | 0.00041670 | No positive TTFT delay in this pair |
| SMALL_40 | -2270.89007099129955 | 0.00066580 | 0.00066580 | 0.00066580 | 0.00066580 | No positive TTFT delay in this pair |
| MEDIUM_10 | 2653.0746869975694 | 0.0006738000000000 | -0.0019792746869975694 | -0.025856946869975694 | -0.264633668699756940 | 0.0002539694805058525283119244223 |
| MEDIUM_25 | 2.1277220075717 | 0.0016738000000000 | 0.0016716722779924283 | 0.001652522779924283 | 0.001461027799242830 | 0.7866629165105330466372942193 |
| MEDIUM_40 | -1149.72136799769953 | 0.00267890 | 0.00267890 | 0.00267890 | 0.00267890 | No positive TTFT delay in this pair |
| LARGE_10 | 2443.0994519934751 | 0.0016709000000000 | -0.0007721994519934751 | -0.022760094519934751 | -0.242639045199347510 | 0.0006839263127977086340889465228 |
| LARGE_25 | 1403.01469800033373 | 0.00409090000000000 | 0.00268788530199966627 | -0.0099392469800033373 | -0.1362105698000333730 | 0.002915792689720651032342684358 |
| LARGE_40 | 276.6013849977755 | 0.0067909000000000 | 0.0065142986150022245 | 0.004024886150022245 | -0.020869238499777550 | 0.02455121473833044681676274354 |
