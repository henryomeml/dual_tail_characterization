# Independent eye timing geometry

Launch `run_gui.bat`. Select a saved continuous run, then use **Shared Phase → Refine shared phase → Compute eye timing geometry**. The existing worker performs the calculation. The Shared Phase tab contains geometry rows, a signed pairwise timing-offset matrix, and the complete-device center spread. The 2UI eye shows the shared axis, independent centers and spans at the fixed decision amplitudes. Display phase only projects these overlays.

Each eye uses the final Task 1 amplitude midpoint and the original saved-sample crossing extractor. Empirical NumPy linear quantiles remain the default. There is no per-eye phase iteration or amplitude recalculation at an independent center. Original fixed-phase EH/EW results stay separate.

`eye_timing.py` provides `geometry`, `compute_eye_timing`, `current_eye_timing`, and `timing_tables`. Geometry retains signed full width, margins and symmetric width; the available symmetric width is separately clamped at zero. Amplitude-closed timing is diagnostic. Failed boundary, exclusion or tail-support checks leave the center unavailable, and any missing center makes complete-device spread unavailable. Missing matrix entries are null, including a missing eye's diagonal; available diagonals are exactly zero.

Task 1 records a SHA-256 source signature over its snapshot and numerical waveform inputs. Geometry checks it before computation and export, records a digest of the complete Task 1 result and settings, and rejects stale or unbound results. Older Task 1 results without source binding require refinement again. Saved run data is treated as immutable. GUI draft generator edits do not alter selected-run ownership.

Export includes `Eye_Timing_Geometry` and `Eye_Timing_Skew` workbook sheets, separate CSV tables, `eye_timing_analysis.json`, and `eye_timing_geometry.png`. The skew sheet stores signed `(i,j)` rows and a separate complete-device spread row. UI values are unwrapped; seconds and ps use the saved symbol period. These are timing offsets, not distribution skewness.

Reproduce the two Task 1 cases and independent connector comparisons:

```powershell
.\.venv\Scripts\python.exe scripts\eye_timing_validation.py
.\.venv\Scripts\python.exe -m pytest tests/test_eye_timing.py tests/test_shared_phase.py tests/test_eye_width.py tests/test_eye_height.py -q
.\.venv\Scripts\python.exe scripts\eye_timing_gui_smoke.py
```

See `runs/eye_timing_validation/report.md`, `boundary_comparison.csv` and each case's workbook for actual results. The reference evaluates the continuous connector using realized endpoint inputs, independently of saved-sample crossing extraction. It shares measured decision amplitudes and accepted-event definitions. Residuals therefore check sampling/interpolation, not a population confidence interval. A fresh Task 1 midpoint residual is distinct from its phase error versus this continuous reference.

## Controlled separated-center preset

Select **PAM4 separated eye centers** under General → Preset. It uses Task 1's symmetric source with only midpoint shifts changed: 0↔1 −0.03 UI, 2↔3 +0.03 UI, 0→2 −0.06 UI, 1→3 +0.06 UI, 3→0 −0.02 UI and 0→3 +0.06 UI; other lanes remain unshifted. The slopes' configured kappa parameter stays 10. The existing rational phase mapping makes the realized midpoint derivative depend on the shifted center; no independent slope adjustment is introduced. Exported configured_lanes.csv includes those derived slopes.

The initial four adjacent-lane shifts cannot control the outer 1% boundaries; the validation saves that initial continuous reference and the four-lane targeted revision separately. No parameter sweep is used. Run:

```powershell
.\.venv\Scripts\python.exe scripts\separated_centers_validation.py
.\.venv\Scripts\python.exe scripts\separated_centers_gui_smoke.py
```

Results go to `runs/separated_eye_centers`, preserving older cases. The workbook contains the existing Shared_Phase and Eye_Timing sheets plus reference comparisons, per-class reference summaries and the two events bracketing each linear quantile. See report.md for the measured/reference boundaries and geometry. `gui_config.json` reloads the complete configuration, including lane overrides.

The **Eye Center Offsets** view and `eye_center_offsets.png` show measured timing offsets relative to the shared axis. Configured lane-midpoint markers (previously orange dotted lines around 0.5/1.5 UI) are omitted from 2UI plots when current timing geometry is overlaid. Independent center overlays still use unwrapped exported centers minus display phase, with no numerical recentering.
