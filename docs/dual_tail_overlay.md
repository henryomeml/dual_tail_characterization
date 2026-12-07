# Dual-tail eye-opening overlay

After converged shared-phase refinement and timing geometry on a selected saved continuous run, choose **Plot → Dual-tail eye-opening overlay** or **Dual-tail line schematic**. The Shared Phase tab also has a shortcut to the density view. These are cached drawing views; neither view regenerates a waveform or recomputes a measurement. Recompute amplitude metrics separately for the complete Task 1-3 export.

For each valid eye at shared phase `ts`, the original empirical amplitude bounds `a_lower`, `a_upper` and midpoint `y` are combined with the original empirical timing bounds `ell`, `r`. If signed EH is positive, the shared phase is strictly inside a positive timing opening, and amplitude/timing support and validity checks pass, `H=min(ts-ell,r-ts)`. The vertices are `(ts,a_lower)`, `(ts+H,y)`, `(ts,a_upper)`, `(ts-H,y)`. Vertical diagonal is EH; horizontal diagonal is the available symmetric shared-axis width `2H`. Separate bar markers remain at `(ell,y)` and `(r,y)` even when one coincides with a diamond vertex. No independent lane alignment or per-eye phase iteration is performed.

Closed amplitude/timing, an axis outside the opening, weak/excluded populations, inconsistent source geometry and missing boundaries produce explicit statuses rather than positive diamonds. Stale Task 1/2 results make the overlay unavailable. Measurement coordinates are always unwrapped common UI; display projection subtracts only `display_phase` when plotting, and exported projection data retains both source and display coordinates.

The white-background grayscale figure uses all eligible raw histogram samples with nearest display interpolation. Integer counts and bin edges are saved independently of grayscale/log mapping and rendered pixels. Black vector overlays have white halos for legibility. The clean schematic contains no raster-density background. Solid, dashed, dash-dot and dotted lines plus eye IDs avoid dependence on color. Straight connecting edges are visual guides, not probability contours or pass/fail masks.

Export selected run while either view is selected to produce:

- `dual_tail_grayscale.pdf`, `.svg`, `.png`.
- `dual_tail_schematic.pdf`, `.svg`, `.png`.
- `dual_tail_vertices.json` / `.csv`, `dual_tail_display_projection.json`, `dual_tail_drawing_settings.json`, `dual_tail_raw_counts.npz`, `captions.txt`.
- Workbook `Dual_Tail_Overlay` and `Dual_Tail_Vertices` sheets alongside existing Tasks 1-3 sheets.

PDF/SVG lines and text stay vector. Only the grayscale density is raster. PNG dimensions are 4500×3480 at 600 dpi, corresponding to 7.5×5.8 inches. Captions are separate from the drawing sheets. Figure numbering is omitted by default; `--figure-number` configures it for the validation export. These are candidates for final filing-format review, not automatically compliant filing drawings.

## Saved separated-center validation

```powershell
.\.venv\Scripts\python.exe scripts\dual_tail_overlay_validation.py
.\.venv\Scripts\python.exe -m pytest tests/test_eye_opening_overlay.py tests/test_eye_timing.py tests/test_shared_phase.py tests/test_amplitude_metrics.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe scripts\dual_tail_overlay_gui_smoke.py
```

Default source is `runs/amplitude_validation/separated`; default new output is `drawings/dual_tail_overlay`. Override with `--source-run` and `--output-dir`. The script reuses the archived configuration and waveform, explicitly sets all four amplitude/timing tails to 0.01, recomputes Tasks 1-3 using unchanged estimators, and compares them with accepted saved results. It checks independent continuous-connector amplitude bounds at the same shared phase and timing bounds at the measured fixed decision amplitudes. Fresh convergence residual, phase error versus reference, individual boundary errors and population support are reported separately.

The existing illustrative two-Gaussian fixture is supplied by `scripts/draw_quantile_methods.py::illustrative_mixture` (weights 0.65/0.35, means 0.25/0.50 and sigmas 0.06/0.08). Its original drawing example is unchanged. The new separate check uses 0.01 in both directions and verifies the weighted full-population CDF/SF sums. It is not a new waveform fit and does not validate the known inaccurate pooled Gaussian EW. Weights describe the whole selected level or edge, with no tail-only renormalization. These clarifying statements do not alter the existing mathematics.

See the output `report.md`, `validation_summary.json`, `boundary_comparisons.csv`, `mixture_formula_check.json` and `accepted_result_comparison.json`. Geometry tests cover every vertex and full marker, diagonal identities, status suppression, display projection, raw normalization and measurement immutability. The real Tk smoke reuses the archived waveform, checks both views and selected-run vector/raster export, and confirms that stale geometry is suppressed.
