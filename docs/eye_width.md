# Fixed-amplitude Eye Width

Generate/select a saved continuous run and compute EH. Open **Eye Width**, choose eye ID (`-1` means all adjacent eyes), amplitude source `eh`, and the explicit EH estimator (default `fitted`). Click **Compute EW for selected saved run**. The amplitude section is the midpoint of that estimator's two EH boundaries at the saved EH phase. No other estimator is substituted if it is unavailable. Alternatively choose `manual` and enter the amplitude in the run's amplitude units.

The controls scroll vertically. Both timing-tail targets default to 0.01. Left/right fit K are explicit and independent. The fixed reference defaults to 1.0 UI on the standard zero-offset 2UI clock; it is independent of display offset, zoom and EH phase. A closed EH blocks crossing analysis unless **Allow diagnostic EW for closed EH** is checked. Such results retain their closed-amplitude status even if timing EW is positive.

**Show crossing histograms / CDFs** plots the accepted left and right samples against their full fitted models. The diagnostic eye selector is display-only and does not rerun analysis. K=1 convergence alone does not validate a Gaussian crossing population. **Overlay EW on 2UI eye** shows the section, empirical boundaries and fixed reference, projected by subtracting the display offset. Rendering changes never calculate crossings or quantiles.

## Clock and extraction rules

For retained central symbol k (indices 1 through N−2), the source window starts at (k−0.5) UI. Its nominal center is at 1 UI. The left edge is the preceding center-to-center segment, the right edge the following segment. Guards and unavailable source support are excluded explicitly. Source segment IDs, central symbol IDs, absolute source clock/sample times, transition class and direction are retained.

For eye i, a segment is eligible if one transmitted level ID is <= i and the other >= i+1. Rising and falling transitions are included with actual observed occurrence weights. Level IDs come from the transmitter, never from thresholding noisy amplitudes. Sides need not have equal counts and are not paired.

Extraction uses the saved final waveform and linear interpolation between adjacent saved samples. Fractional clock endpoints are interpolated from the same saved samples. No analytic connector reconstruction, smooth pixels, histogram intensity, spline, trace realignment or modulo wrapping enters extraction.

One unambiguous crossing is accepted. No crossing is missing. Multiple crossings and two or more consecutive samples exactly at the section (a plateau) are ambiguous and excluded. Each source segment owns `[start,end)`: its start vertex may count once; its end belongs to the next segment. Exact vertices are not also counted by a sign-change interval. A physical segment may serve opposite edges for neighboring central symbols, but is measured once and projected separately onto their unwrapped common clocks. Endpoint-ownership exclusions remain visible.

The first estimator is explicitly conditional on eligible transitions with accepted unique crossings. Eligible, accepted, missing, ambiguous and invalid-support counts are exported separately for each side and by transition/direction. Default quality controls require 20 accepted crossings per side and at most 1% excluded eligible events. Material exclusions leave numerical conditional estimates available but flag them **conditional_incomplete**, with **not fully validated** population quality. No eligible events or insufficient accepted samples produce unavailable values, never zero widths. N×alpha is reported on each side; the default weak-tail threshold is 10 observations.

## Boundaries and units

The left inward boundary ell is the late-time quantile at 1−alpha_left. The right boundary r is the early-time quantile at alpha_right. Signed full width is `r−ell`; their midpoint is `(ell+r)/2`. Margins are `t_ref−ell` and `r−t_ref`. The symmetric common-axis width is `2*max(0,min(margin_left,margin_right))`, equivalently `max(0,EW_full−2*abs(timing_center−t_ref))`. Full EW and margins remain signed; nonpositive full EW is timing-closed. A negative margin means the fixed reference lies outside that side of the opening.

`timing_center` is only the midpoint of boundaries at this fixed amplitude. It is not an independently optimized eye center. Every time quantity is exported in UI, seconds and ps. Crossing times use the common source-clock axis, while source-crossing fields retain absolute source times. A reference change alters margins and skew, not crossing events or full EW.

Empirical quantiles use NumPy linear / Hyndman–Fan type 7. Left and right fits reuse the scoped 1D EM fitter independently, operating in UI. The variance floor defaults to 1e-10 UI² (converted to seconds² by multiplying by symbol_period²), with seed 123, three data-only starts for K>1, 500 iterations and mean-log-likelihood tolerance 1e-7. Full weighted CDF/SF inversion is reused; the left upper quantile solves SF directly. Fits never receive prescribed parameters or component labels.

Populations whose spread is <= the explicitly recorded 1e-10 UI point-mass tolerance remain empirical point masses. Their fitted estimate is unavailable with a reason; no finite Gaussian sigma is invented. The tolerance accounts for source-clock subtraction precision and is configurable. Waveform timing references remain unavailable unless independently supplied; neither a fit nor the empirical quantile becomes prescribed truth. Direct Gaussian/mixture fixtures have separately known distributions.

## Run ownership, stale results and exports

EW settings and results belong to each immutable saved run. Changing EW controls invalidates EW. Editing or recomputing EH invalidates dependent EW, with an EH signature checked again when the worker result arrives. Generation edits remain draft inputs; the selected saved run and run ID remain explicit. Replot never runs analysis. Independent finite-lane ensembles have no preceding/following continuous symbol edges and are explicitly unsupported for this EW milestone.

Export selected preserves all existing EH exports and adds **EW_Settings**, **EW_Crossings**, **EW_Event_Status**, **EW_Components**, **Eye_Width**, and **EW_Validation** sheets with corresponding CSV files. `eye_width_analysis.json` includes the event ledger, quality/fit/reference statuses and dependency signature. Uncomputed/stale EW exports have an explicit status and no invented zeros. Export does not silently compute EW. Existing worksheet splitting/row-limit handling is reused. `ew_eye_<id>_diagnostics.png` saves the histogram/CDF plots when an EW result exists.

## Reproduce validation

```powershell
.\run_gui.bat
.\.venv\Scripts\python.exe scripts\ew_validation.py --output runs\ew_validation
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\ew_gui_smoke.py
```

The default script uses 40,000 observations per side for five independent seeds in direct Gaussian, unequal-target/unequal-sigma, mixed-left and closed-width fixtures. The Gaussian reference is approximately 0.906946 UI (90.6946 ps at 100 ps/UI). Direct raw populations and component labels are NPZs; they have no physical source segments and are kept separate from waveform event ledgers. Individual boundary errors, full-EW errors, across-seed mean/SD/max error and timing open/closed agreement are reported separately.

Waveform examples are clean PAM4, the existing impaired endpoint-mixture preset, and a filtered/sample-noisy waveform. They retain their actual saved crossings and have no presumed Gaussian timing reference. A deterministic NRZ check independently solves the configured warped normalized logistic for rising/falling transitions and midpoint shifts, then records saved-sample interpolation error at 16/32/64/128 samples/UI. No timing-jitter generation is added.

Review `runs/ew_validation/report.md`, `validation_results.xlsx`, `error_summary.csv`, `interpolation_validation.csv`, and waveform subdirectories. This milestone adds no center-eye iteration, multiple-slice refinement, automatic component selection, or BER/SER conversion. Internal amplitude DJ/RJ diagnostics remain separate.


## Crossing population diagnostics

The GUI **Eye Width** view uses the selected run and selected eye to show left survival and right CDF curves, each with full-probability and tail zoom views and an aligned ordered-transition strip. Empirical curves are right-continuous steps, preserving jumps. Markers use the estimator's reported NumPy linear quantiles and full-mixture boundaries without shifting them to intersect the step. The configured tail target is shown, including non-1% targets. All three axes for an edge share time limits.

Strip labels count observations in visually indistinguishable display columns (600 columns across the axis); point locations are their mean and sizes increase with count. This display aggregation affects neither the ECDF nor exported crossing times. Class row labels also show the total accepted count. Both edges can contain rising and falling transitions, determined from ordered transmitted levels.

`ew_crossing_classes.csv` / workbook sheet `EW_Crossing_Classes` summarize eligible, accepted, excluded counts and reasons, shares relative to every accepted event of the eye and edge, and accepted minimum/median/maximum times. These are derived from existing event records and do not rerun extraction or fitting. Direct timing-distribution benchmarks without transmitted labels have no class rows.

Replot the saved clean PAM4 validation result without regenerating or refitting:

```powershell
.\.venv\Scripts\python.exe scripts/ew_crossing_diagnostics.py
```

Outputs and validation report: `runs/ew_crossing_diagnostics/`. New GUI run exports include these diagnostics through the existing selected-run export path.


## Analytical deterministic connector reference

For deterministic shared-endpoint runs, the Eye Width view overlays an analytical staircase and its boundary markers. Locations use the continuous generator's endpoint-normalized logistic, including its rational phase mapping and per-lane kappa/center. With h=(Vth-A)/(B-A), the inverse is q=1/2+2/kappa*atanh((2h-1)*tanh(kappa/4)), then u=q*center/((1-center)*(1-q)+q*center). The generator's small-kappa linear branch uses q=h. Segment source coordinates and the common eye clock are validated; local phase maps to u for the left edge and 1+u for the right edge.

This is an **analytical timing reference with observed class weights**. Crossing locations never use extracted crossings or saved sample interpolation. Counts supply weights separately for each eye/edge. Rows remain separate when classes share a crossing time. Quantiles use the discrete inverse, retaining CDF probability immediately before and at the selected jump and its contributing classes. The empirical NumPy linear/type-7 convention is unchanged.

New selected-run exports: `ew_analytical_reference.json`, `ew_analytical_classes.csv` / `EW_Analytical_Classes`, `ew_boundary_comparison.csv` / `EW_Boundary_Comparison`, `ew_reference_widths.csv` / `EW_Reference_Widths`. Invalid configured segments remain flagged and invalidate the edge reference without renormalizing surviving weights. No deterministic pair reference is invented for filtered, noisy, mixture or context-dependent models. In the supported generator each ordered pair has one configured connector parameter set.

Run `./.venv/Scripts/python.exe scripts/ew_analytical_validation.py` to validate the original saved clean PAM4 run without regenerating or fitting. Results and the report are in `runs/ew_analytical_validation/`. Per-class exports include a separate sampled-connector interpolation prediction, solely to explain the empirical/reference residual; this prediction is never used as the analytical reference.


## Experimental actual-waveform timing stress

`./.venv/Scripts/python.exe scripts/ew_waveform_stress.py` runs seeds 0–9 with 107,000 PAM4 symbols per seed at 128 samples/UI, starting from the saved clean PAM4 configuration. It freezes the bottom-eye decision amplitude at the clean value and retains the existing clock reference. Class assignments come from the clean continuous analytical crossing locations. The nearest classes on the left/right get uniform +/-0.030 UI shifts; the next nearest get +/-0.015 UI.

The shared-endpoint waveform generator now accepts an optional experimental `transition_warp=(source_phase, target_phase)` argument to `assemble_shared_waveform`. It evaluates the configured continuous connector through a piecewise affine time map fixed at both endpoints and passing through the intended crossing. One independent random draw per physical transition is reused wherever the event enters either edge population. Normal waveform generation takes the original unchanged branch. GUI generation defaults and configuration schema do not change.

The EW extractor has an optional `before_fit` observation callback. The stress script uses it to calculate configured reference supports and observed accepted class weights before running the existing pooled fit. The callback never changes the samples, settings, extraction, or returned measurements. Any exclusion prevents unconditional stress laws from being silently used as accepted-population references.

The class-aware model is confined to the experimental module/script: deterministic classes use exact sample-median atoms, stressed classes use sample-minimum/sample-maximum bounded-uniform MLEs. It receives no configured timing support. The generalized inverse handles continuous segments, empty gaps and point-mass jumps explicitly. The empirical estimator remains the default, with the pooled Gaussian K=1 per edge retained as the comparison.

Outputs in `runs/ew_waveform_stress/` include signed boundary/width errors, median and maximum absolute errors, actual counts/exclusions, observed class weights, reference/fitted supports, per-seed checks, an XLSX workbook and representative plots. All seeds retain realized physical-event perturbations and extracted-crossing NPZ arrays; seed 0 also retains the sampled waveform. `gui_config.json` alone does not contain the experimental stress: rerun through the script and `stress_config.json`. The zero-stress check reuses the original 4096-symbol/32-sample clean configuration and checks exact waveform reproduction and unchanged empirical/pooled results.


## Bounded nonuniform timing-law robustness

```powershell
./.venv/Scripts/python.exe scripts/ew_waveform_stress.py --law beta22
```

This keeps the setup, supports, endpoints and warp, changing only draws to delta=h*(2*B-1), B~Beta(2,2). Output defaults to `runs/ew_waveform_stress_beta22/`. `--law uniform` remains the default and preserves the original uniform RNG draws. Beta output is guarded against overwriting the uniform benchmark.

The exact Beta reference uses z=clip((t-tc+h)/(2*h),0,1) and CDF 3*z*z-2*z*z*z, plus deterministic point masses and recorded edge-specific class weights. The reference generalized inverse solves the continuous CDF between support/jump knots and puts quantiles inside jumps exactly at the atom. Reference construction precedes fitting. The experimental fitter is unchanged: it continues to assume point/uniform classes, receives no Beta parameters or prescribed supports, and estimates uniform extrema only from its input samples.

Both `interpolated` and `exact_continuous` comparisons use the same accepted event identities. The exact series uses configured nominal crossings plus realized offsets retained in `continuous_crossings.npz` and `physical_event_stress.npz`, then refits the same empirical, pooled K=1 and point/uniform estimators. Every error calculation uses the new reference law, not the old uniform reference. `boundary_estimates.csv` records per-seed signed errors for both boundaries before width. `error_summary.csv` includes median/max absolute errors and mean signed errors; `seed_comparisons.csv` and the report show class-aware wins over empirical separately for each edge. `uniform_comparison.csv` compares saved uniform benchmark statistics without changing those files.

The support and zero mean are fixed but RMS changes: uniform shifts have RMS h/sqrt(3), versus h/sqrt(5) for Beta(2,2). Interpret this as robustness to this specific bounded nonuniform law, not an equal-RMS shape-only change. A small EW error cannot establish correct boundaries: same-sign shifts can cancel, while opposite-sign inward shifts can reinforce a width error.

