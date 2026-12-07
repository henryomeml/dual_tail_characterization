# Runnable PAM4 EH stress experiments

## What prevented the intended edits

The existing Level Properties → configuration → generator path supports one Gaussian per shared level; its mean/sigma edits propagate correctly. The lane popup's Apply also commits its validated snapshot. Shared lane endpoints are deliberately derived read-only parameters. They cannot be edited independently without breaking endpoint sharing. The missing feature was a per-level endpoint mixture: neither changing symbol order nor increasing one Gaussian sigma can create two bottom-level components.

There was also a workflow ambiguity: loading/editing draft inputs preserves the selected completed run. Replot, Compute EH and Export selected act on that saved run, not on newly edited generator inputs. The GUI now labels this distinction, reports the selected run ID, and provides Generate and Compute EH. Starting a new generation clears the previous plot immediately; failure displays the new run's error rather than leaving an old successful figure visible.

No confirmed defect was found in ordinary level-edit propagation or the existing lane popup's Apply path. Tests verify both. The missing mixture capability and draft/saved-result ambiguity were addressed without making derived shared lane fields editable.

## GUI steps

1. Launch `.\run_gui.bat`.
2. Select one of the five names in **Stress Preset** and click **Load draft**. This loads shared endpoints, levels [0,1,2,3] V, kappa 10, zero midpoint shifts, no channel or sample noise, 160,000 symbols, seed 123, and 16 samples/UI. Draft changes do not alter completed runs.
3. Optionally click **Level Components…**. Edit the row's level ID, unique component ID, weight, mean and sigma. Row **Apply** updates the popup draft; **Apply Components** validates all levels and commits it to the main configuration. Weights must sum to one per level within 1e-12. Negative weights/sigmas, missing levels, duplicate IDs and nonfinite parameters are rejected. No materially invalid weights are normalized.
4. Click **Generate and Compute EH**. It validates the current inputs, creates/selects a new saved run, generates its shared endpoints, then computes prescribed, empirical and fitted EH on the existing worker. The action fixes measurement phase 0.5 UI and tails 0.01/0.01 and uses the configured component counts for fitting. The clock phase appears at 1.0 UI in the zero-offset 2UI view.
5. Inspect **Eye Height**, **Show Eye Height analysis plot**, and **Plot view → 2UI eye**. Click **Export selected** to save the selected snapshot and analysis. Editing inputs after generation requires a new generation; changing measurement settings instead requires EH recomputation. Switching Raw Counts / Smooth Eye only redraws cached numerical results.

With explicit components active, amplitude means/sigmas must be edited in Level Components. Level Properties and derived lane endpoints remain nominal references; the GUI makes this scope explicit rather than silently ignoring scalar changes. Ordinary single-Gaussian configurations continue to use editable Level Properties. Component definitions are saved in configuration JSON and can be reloaded. Other waveform modes keep their existing distribution rules; converting a mixture into single-sigma independent lanes is rejected rather than silently approximated.

## Presets

| Preset | Bottom distribution | Top sigma | Reference bottom / middle / top EH (V) |
|---|---|---:|---|
| EH Baseline | N(0, 0.10²) | 0.10 | +0.534730 / +0.534730 / +0.534730 |
| EH High RJ Small Opening | baseline | 0.30 | +0.534730 / +0.534730 / +0.069461 |
| EH High RJ Closed | baseline | 0.35 | +0.534730 / +0.534730 / −0.046857 |
| EH High DJ Bottom Split | equal weights at −0.50/+0.50, each sigma 0.10 | 0.10 | +0.061990 / +0.534730 / +0.534730 |
| EH Combined Small Openings | split as above | 0.30 | +0.061990 / +0.534730 / +0.069461 |

Levels 1 and 2 are unchanged N(1,0.10²) and N(2,0.10²). References are computed from the full weighted CDF/SF, not hard-coded. Negative EH is closed, not unavailable. RJ/DJ names here describe amplitude-domain within-/between-component variance controls. Independently selected mixture labels do not establish a deterministic physical source. Negative electrical amplitudes are allowed; these are not calibrated nonnegative optical powers.

## Generator and reference separation

The symbol stream and endpoint Gaussian Z stream preserve the original SeedSequence convention. A separate categorical stream supplies one uniform per symbol, including for single-component levels. Each symbol's component ID, configured component mean/sigma, uniform, Z and realized endpoint amplitude are saved. The endpoint is reused by both adjacent logistic segments. Matched streams keep unchanged endpoint populations identical across presets within a seed.

At symbol centers the reference uses configured mixture weights, not observed component frequencies and not a pooled Gaussian approximation. The fitter receives only the level-conditioned amplitude samples and explicit K: [1,1,1,1] or [2,1,1,1]. Component labels are retained for generator checks and never passed to fitting. Away from symbol centers, interpolation changes the distributions; endpoint references remain unavailable to EH there. Internal variance diagnostics remain separate. The stress action computes EH; [fixed-amplitude EW](eye_width.md) is available separately in the Eye Width tab.

## Study and exports

Run from the project directory:

```powershell
.\run_gui.bat
.\.venv\Scripts\python.exe scripts\eh_stress_study.py --output runs\eh_stress_study
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\eh_stress_gui_smoke.py
```

The default study uses five independent seeds [123,456,789,1011,2027], 40,000 direct observations per level per numerical case, and matched per-level random draws within each seed. All 25 case/seed directories retain CSV, JSON, NPZ, individual validation workbooks and eye-boundary-span figures. The five continuous demonstrations use the first seed and 160,000 random symbols each; actual per-level counts are reported. The direct-population benchmark is explicitly separate from the continuous waveform realization.

The root `validation_results.xlsx`, `all_estimates.csv`, `error_summary.csv`, and `study_summary.json` retain case/seed IDs and report both boundary errors and EH error. `std_error` denotes the sample standard deviation of errors across seeds (ddof=1), not a standard error of the mean. Open/closed agreement and unavailable estimates are reported without seed retries. Statistical summaries do not establish BER/compliance targets.

Continuous exports include `configured_level_components.csv`, full component definitions in `gui_config.json` and waveform metadata, `waveform.npz` with saved `experiment_endpoint_component_ids`, and the existing waveform/count/figure/workbook outputs. Use `eye_2ui_raw_counts.png` or `eye_2ui_smooth.png` for the consistent-axis comparison: all five use −1.5 to +5.0 V and zero display offset. The study checks that saved samples fit inside those common limits before exporting. Capped vertical lines in EH plots are labeled **eye-boundary spans**, not confidence intervals; across-seed uncertainty is reported separately as error statistics.

For a smaller exploratory study, set `--samples-per-level`, `--continuous-symbols`, or `--seeds` explicitly. `--skip-continuous` runs only the numerical benchmark. These options change sampling support and must be reported; the shipped validation uses the full defaults.
