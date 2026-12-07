# Center-eye selection and shared-phase refinement

Use the GUI **Shared Phase** tab on a selected saved continuous run. The **Refine shared phase** action runs on the existing background worker. It never generates a new waveform, changes a lane, or replaces the saved fixed-phase EH/EW results. Draft generator edits do not change the run being analyzed. Independent finite-lane ensembles have no shared continuous clock and are explicitly unsupported.

## Coordinates and estimator

Initial phase is on the existing common 2UI clock, default 1.0 UI. The allowed interval is [0.5,1.5) UI. It corresponds to the existing transmitted-symbol sampling phase `t-0.5` after the symbol boundary, in [0,1). There is no modulo wrapping, trace recentering, or dependence on display offset.

Amplitude values are linearly interpolated between saved waveform vertices at each valid symbol's requested sampling time. Conditioning uses the existing transmitted-symbol level IDs. The fixed-phase EH helper is reused and its empirical rows selected; its fitted/reference rows do not drive refinement. Timing uses the existing saved-waveform crossing extractor, eligibility rules, unique-half-open source segments, occurrence weights, exclusion accounting and empirical quantiles. The default estimator is NumPy `method="linear"` / Hyndman-Fan type 7. No adaptive fitting or new performance metric is introduced.

## Retained center and midpoint updates

At the initial phase, choose the minimum supported valid signed EH; ties choose the lowest eye ID. Retain that center-eye ID for the entire run. A different later minimum is recorded in the iterations/result and reported separately as final minimum-EH eye.

At every evaluated phase, obtain the selected eye's inward amplitude boundaries and their midpoint. Extract left/right crossings at that new amplitude and calculate the late left and early right quantiles with the selected tail targets. The undamped proposed phase is their midpoint. Recompute **all eyes** at the candidate phase, then calculate fresh center-eye crossings there; preceding amplitude/timing boundaries are not reused as candidate measurements.

Defaults are phase tolerance 1e-4 UI, amplitude-midpoint tolerance 1e-4 times the selected eye's nominal adjacent-level spacing, maximum 20 updates, one-sided tails 0.01, minimum N*alpha=10, minimum 20 accepted crossings and maximum 1% exclusions per edge. The relative amplitude tolerance and its absolute amplitude value are both exported. Display coordinates are formed only by subtracting the chosen display offset when plotting.

Convergence requires recomputed valid supporting populations, phase change within tolerance, amplitude-midpoint change within tolerance, and a fresh fixed-point residual within phase tolerance. The residual is `(ell(final)+r(final))/2 - final_phase`, not a reused previous-phase midpoint. Update count excludes the initial evaluation (iteration zero).

Explicit statuses include `converged`, `closed_center_eye`, `missing_valid_boundaries`, `inadequate_tail_support`, `unacceptable_crossing_exclusions`, `phase_outside_interval`, `two_cycle`, `iteration_limit` and `waveform_unavailable`. A closed selected center eye stops rather than being replaced. Signed EH/EW remain signed. Two-cycle detection compares repeated phase/midpoint states and never calls a cycle convergence. No damping is used. Failed runs retain history and identify final-stage rows as `last_unconverged`; convergence is never inferred simply from termination.

## GUI and output

Controls expose initial common phase, four tail probabilities, both tolerances, update limit and population-quality thresholds. Results show retained/final-minimum eyes, initial/final phase, status, iteration count, fresh residual, an iteration table, and initial/final eye-height tables. The 2UI plot overlays initial and final (or last unconverged) phases. **Show phase / EH iteration diagnostic** plots evaluated phase, fresh timing midpoint and signed center-eye EH versus update number. Rendering never re-runs measurements.

Measurement-control changes invalidate only the shared-phase result. Ordinary EH/EW changes do not silently alter this independent settings group. Results/settings are owned by the immutable selected run and worker token. Export uses that run rather than draft controls and reuses the existing workbook conventions.

Files include `shared_phase_analysis.json`, `shared_phase_diagnostics.png`, and the following CSV/workbook groups:

- `shared_phase_settings.csv` / **Shared_Phase_Settings**: settings, units, estimator, interval, tolerances, center identity, status and final residual.
- `shared_phase_iterations.csv` / **Shared_Phase_Iterations**: evaluated phase, amplitude/timing boundaries, midpoint, signed EH/EW, candidate phase, changes, residual, population counts, tail support/exclusion flags and status.
- `shared_phase_eyes.csv` / **Shared_Phase_Eyes**: separate initial and final/last-unconverged boundaries, EH and midpoint for every eye, including retained and current minimum identity.

## Targeted validation

```powershell
./.venv/Scripts/python.exe scripts/shared_phase_validation.py
./.venv/Scripts/python.exe -m pytest tests/test_shared_phase.py -q
./.venv/Scripts/python.exe scripts/shared_phase_gui_smoke.py
./run_gui.bat
```

Numerical examples/reports are in `runs/shared_phase_validation/`; Tk smoke evidence is in `runs/shared_phase_gui_smoke/`. The symmetric PAM4 model has equal probabilities and mirrored Gaussian endpoint spreads, symmetric in distribution about 1 UI. Finite samples have quantile uncertainty; exact empirical symmetry is not assumed. The asymmetric example shifts rising lane midpoints by +0.06 UI and falling midpoints by +0.02 UI, preserving shared endpoints. A separate continuous-connector reference evaluates the known realized finite population and solves crossings without reading sampled amplitudes or extractor roots. Its conditioning, quantile convention, uncertainty and one 128-to-256/UI resolution check are recorded in the report.

Valid convergence, agreement with the independent reference and a change in EH are separate findings. The timing-midpoint update does not inherently maximize EH. Independent per-eye center/skew calculations are Task 2; adaptive fitting remains separate.
