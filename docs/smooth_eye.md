# Smooth Eye display rendering

## Controls

The **Eye Rendering** selector above the plot, and in Plot controls, offers:

- **Raw Counts**: original time/amplitude histogram bins, nearest-neighbor display,
  all eligible numerical samples, existing linear/log count normalization.
- **Smooth Eye**: antialiased trace coverage, **2×** supersampling by default;
  **4×** is optional. The existing maximum trace count is retained (300 by default).

Changes automatically redraw the selected stored run after a short typing debounce.
They do not call generation, fitting or measurement services. The manual Replot
button remains available. Supersampling is disabled in Raw Counts. Both the 1UI
transition pattern and 2UI eye use the same controls and source-window conventions.
Smooth Eye always uses the first eligible traces in source order, deterministically,
and labels **displayed / eligible** counts. Raw Counts ignores the display subset
limit and includes every eligible numerical sample.

The former style/density-edge fields remain readable in plot-settings JSON for
compatibility; the two explicit Eye Rendering choices replace their GUI controls.
New GUI sessions select Smooth Eye 2×. A programmatic PlotSettings with no new
fields uses Raw Counts as its safe default. Scientific configuration defaults,
test patterns, lane settings, saved customizations and run selection are unchanged.

## Source fidelity

For unfiltered shared-endpoint Option 1 or history-dependent Option 2, the renderer
can evaluate the exact endpoint-preserving connector on a finer **display** grid.
It uses saved realized endpoint values, actual consecutive symbol classes, and each
lane's kappa and midpoint shift. Endpoint amplitude fluctuations are preserved.
Before doing so, it checks agreement with the saved sample vertices of that window;
a modified window falls back to its saved polyline. Additional impairments or a
missing endpoint model also force the saved-sample path. The independent trace-offset
model is eligible only when its saved endpoints and connector reproduce its samples.
Sample-independent noise always uses saved sample vertices.

Filtered/convolved waveforms, sample-wise noise and modified traces are drawn from
saved samples as connected line segments. Every interior saved vertex is retained;
only the window-edge clipping values use linear interpolation. There are no splines,
no overshoot-producing interpolation, and no Matplotlib path simplification. Unrelated
traces are separate paths, never joined. A 2UI window may span parts of three source
segments when its common display offset is nonzero; the actual source segments are
used rather than assuming two identical lanes. No trace is independently recentered.

Exact display evaluation can show curvature between coarse saved samples more
faithfully than a saved polyline. It does **not** replace the stored waveform or
change crossing/quantile calculations based on those samples.

## Coverage and intensity

Each trace is rasterized with Agg antialiasing into one reusable supersampled
coverage canvas. Alpha coverage is added in **linear space** to one float accumulator,
then downsampled by block area averaging. Only after downsampling is grayscale/color
and linear/log intensity mapping applied. There is no Gaussian blur of the histogram.
A bounded vertical-region add is numerically identical to a full-image linear sum
and is tested against an independent full-image reference.

The effective stroke width is one final-image pixel at either 2× or 4×, accounting
for display-grid scaling. The final display grid is capped at 960×600 with its aspect
ratio retained. The high-resolution RGBA canvas and float accumulator use roughly
74 MB at the maximum 4× grid, plus paths and existing numerical arrays. A full image
is not retained for each trace. Two small final-coverage images and two numerical
histograms can be cached per Figure; weak references avoid retaining obsolete runs.

Intensity is coverage divided by the displayed trace count. The fixed linear scale
is 0..1, or fixed log scale 1e-4..1. The colorbar is **Relative display intensity**,
not Sample count. Count intensity and trace coverage are different quantities and
should not be compared as interchangeable probabilities. Physical population spread
still follows the selected waveform/noise model; rendering does not force constant
amplitude noise or artificially open an eye.

## Data separation and export

The renderer returns only integer raw histogram counts and numerical bin edges to
the existing raw-export interface. Coverage pixels remain display products. Waveform
arrays, endpoints, source pattern indices and internal-analysis tables are untouched.
Raw histogram extraction is cached across mode/supersampling changes when its source,
phase, conditioning and bin settings are unchanged. No measurements are rerun.

Exports retain all existing waveform, CSV, JSON, NPZ, workbook and raw-eye products.
The selected run additionally gets:

- eye_1ui_smooth.png and eye_2ui_smooth.png (2UI omitted for independent finite lanes).
- eye_1ui_raw_counts.png / .npz and eye_2ui_raw_counts.png / .npz.
- rendering_summary.json plus an eye_rendering group in summary.json.

PNG Description metadata and the rendering summaries record mode, supersampling,
trace IDs/counts, eligible count, source method, phase, limits, pixel grid, stroke
width, rendering time and immutable snapshot fingerprint. Smooth PNG metadata points
to its numerical raw-count NPZ. No coverage image is exported under a histogram-count
name. Existing eye_*_counts.npz retain their original base-export convention; the new
*_raw_counts.npz are paired with the selected GUI display phase, population and bins.

Export uses the selected stored run and settings captured when Export is clicked,
not current science-input edits. Tk/embedded Figure updates stay on the main thread;
generation/export retain the existing worker and busy-state isolation.

The current backend does not provide EH/EW/GMM fitting; its unavailable statuses are
preserved. Tests verify that existing analysis tables, numerical polyline crossings
and sample tail quantiles are unchanged. No rendered-pixel measurement is introduced.

## Comparison and verification

scripts/smooth_eye_comparison.py loads **one persisted waveform.npz and GUI snapshot**.
It never calls generation or analysis. The default source is the existing
runs/pattern_validation/prbs13q_shared run. All source CSV/JSON/NPZ files are hashed
before and after and must remain byte-identical. The comparison uses a fixed first
eligible subset, amplitude limits, phase 0.073 UI, 9×5 inch / 150 DPI figure size,
grayscale map, fixed relative-intensity scale and one-pixel stroke widths.

It exports the current native saved-sample trace baseline, Smooth Eye 2× and 4×,
and a steep-crossing pixel close-up with identical coordinates. Raw Counts and the
previous interpolated-density display are separate references because they visualize
counts rather than coverage. The close-up intentionally enlarges the final display
pixels without recomputing a higher-resolution zoom. Coverage-only NPZ output is
explicitly named display_intensity_only.npz and is not a numerical histogram.

The conditioned example displays 65/65 eligible traces. A separate full-population
benchmark uses the same first 300 eligible traces for both factors. On the recorded
run, 4× gives only a slight improvement in faint subpixel edges over 2×; there is no
material new waveform information. At 300 traces, uncached redraws were approximately
4.5 s (2×) versus 13.0 s (4×), with cached redraws about 0.8–1.1 s. These are local
measurements, not universal guarantees; exact timings are in comparison.json. Retain
2× for normal interactive work; 4× is most useful for final figures or smaller display
subsets. Reducing the display trace limit does not change Raw Counts or analysis.

Windows commands, from the project directory:

```powershell
.\run_gui.bat
# If the saved pattern source does not yet exist, generate it once:
.\.venv\Scripts\python.exe scripts\pattern_demo.py
.\.venv\Scripts\python.exe scripts\smooth_eye_comparison.py --input-run runs\pattern_validation\prbs13q_shared --output runs\smooth_eye_comparison
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\smooth_eye_gui_smoke.py
```

Comparison figures, metadata and measurements are under runs/smooth_eye_comparison.
GUI verification artifacts are under runs/smooth_eye_gui.
