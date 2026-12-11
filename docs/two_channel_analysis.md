# Two-channel analysis and comparison — Part 2

Launch `run_gui.bat` from `C:\dev\codex\dual_tail_characterization` and open
**Two-Channel Import…**. The generator, environment and launcher are unchanged.
Use the existing import preview to load either or both channels. These are numerical
receiver-conditioned measurements; they are not a recovery of missing transmitted labels.

## Example workflow

1. Generate the examples and verification export:

   ```powershell
   Set-Location C:\dev\codex\dual_tail_characterization
   .\.venv\Scripts\python.exe scripts/two_channel_analysis_demo.py --gui-smoke
   .\run_gui.bat
   ```

   The script uses the Part 1 files under `runs/two_channel_import` for GUI checks.
   If those files are absent, first run `scripts/two_channel_demo.py`.

2. In Two-Channel Import, load `runs/two_channel_part2/known_pam4.csv` as Channel A:
   amplitude column `amplitude_V`, time column `time_ns`, no segment-ID column,
   amplitude unit V, time unit ns, **Continuous waveform**, symbol period **100 ps**
   (equivalently symbol rate **10 GBaud**), PAM4, nominal phase offset 0 UI.
   Choose and preview the file, then **Accept validated import**.

3. Open **A analysis settings…**. Set `levels` to `[0, 1, 2, 3]` in volts.
   Defaults keep all four tails at 0.01. Method selects empirical, fitted, or both.
   The accepted Task 1/2 center selection/refinement remains empirical; fitted results
   are reported separately at the resulting channel-local phase, not used to replace
   the accepted Task 1 center-selection rule.

4. Click **Analyze A**, **Analyze B**, or **Analyze both**. Analyses run independently
   on worker threads. A failed/missing channel does not cancel the other. The status area
   reports selected center, shared-phase status, supported metric count and an unavailable
   reason. **Channel Comparison…** shows each channel's values/status and scalar B-minus-A
   differences. Scroll/resize columns to inspect reasons. The table refreshes on changes.
   Solid and dotted horizontal eye overlays distinguish supported empirical and fitted
   amplitude boundaries; the vertical dashed line is the shared or declared initial slice.

5. For a simple comparison, load the same known CSV in B using the same units/settings.
   For a unit-conversion check the CLI example uses the same numerical capture in mV
   with nominal levels `[0,1000,2000,3000]` and an amplitude variance floor of 0.01 mV²,
   equivalent to A's 1e-8 V². No extra waveform is simulated for B.

6. Click **Export comparison…** and choose an output root, such as
   `C:\dev\codex\dual_tail_characterization\runs`. A fresh UTC-timestamped
   `channel_comparison_...` directory is created. It contains `comparison.json`,
   `comparison.csv`, per-channel metric CSVs, and `channel_comparison.xlsx` using the
   existing workbook exporter. JSON retains population counts, components, fit statuses,
   crossing events/exclusions, refinement history, Task 2 geometry, amplitude moments,
   settings, source-array signature, capture metadata and software commit/dirty status.
   Unavailable numeric values are JSON null and empty CSV cells, with separate reasons.
   The normal generator **Export selected** remains separate.

## Population adapter and eligibility

No numerical samples are taken from preview decimation, pixels, or density normalization.
The adapter consumes original arrays and declared time units, period, phase and boundaries.
It creates no joined waveform and does not resample or align channels.

The files have no transmitted-symbol column. The explicit receiver decision rule is:
nominal centers at `k+0.5` UI after subtracting the user's folding reference; assign a fixed
level from declared adjacent-center midpoint thresholds. The nominal observation must also
be within `nominal_level_tolerance_fraction` (default 0.35) times the smaller adjacent
declared spacing of that level. Unsupported/ambiguous decisions are excluded and counted,
not invented as transmitted classes. Declared PAM order alone is insufficient: each needed
conditional population must actually have observations and pass tail support.
This rule can produce different populations from transmitted-label analysis when decision
errors occur. Receiver-conditioned metrics must not be represented as transmitted-truth
validation or blind level recovery. The controlled equivalence fixture verifies the
decisions against its known transmitted labels before comparing results.

One amplitude observation per supported nominal UI is obtained by linear interpolation at
the requested phase. Slice settings are the initial shared phase and interpolation support;
no averaging-width window is introduced into the accepted point-slice estimator. The
maximum bracketing sample gap is configurable (default 0.25 UI). End-of-segment or inadequate
support excludes that slice and is reported. Classification at the nominal center must
itself be supported; a supported shifted slice does not invent an unknown nominal label.

Every crossing is extracted with the accepted unique-half-open routine between consecutive
supported nominal centers **inside one original segment**. Actual saved vertices and linearly
clipped segment endpoints are used, never a uniform sampling assumption. Each physical
transition is extracted once per amplitude section and can project into separate left/right
populations using the accepted central-center-at-1-UI coordinate. Continuous input uses the
existing interior-central-symbol eligibility rule; captured segments use only the supported
edge population within that segment. There is no interpolation or crossing across unrelated
segment endpoints. Unknown receiver classes and invalid support have explicit diagnostics.

Captured 1UI records often support EH but not both EW populations. Captured 2UI records may
support both; availability is determined by actual centers, transitions and counts, not the
capture label alone. Inadequate tail population, fit failure, point-mass fit unavailability,
crossing exclusions or refinement failure remain explicit. Valid initial-slice EH can remain
available when shared-phase refinement is unavailable. Closed signed EH is retained and
identified; timing at a closed amplitude eye is diagnostic only. Optional Task 2/moment-stage
failure does not erase otherwise valid boundary measurements.

Accepted EH empirical linear quantiles, full weighted mixture CDF/direct-SF quantiles,
crossing-population estimator, empirical retained-center refinement, Task 2 geometry and
descriptive moment formulas are called directly. Only adapter dispatch was added to EH/EW
run entry points. Gaussian component counts, floors, seed, iteration/tolerance controls,
tail support/exclusion thresholds and refinement tolerances are exposed per channel.
Variance floors retain amplitude² or UI² units. No side-specific or truncated DJ/RJ is added.

## Comparison and freshness

Corresponding eyes are lower-to-upper indexes only when PAM orders match. Compatible
scalar differences are **B minus A**, converted to A's displayed unit. Recognized unit
families include V/mV/uV, W/mW/uW/nW, A/mA, seconds and UI. Unknown equal unit labels may
be compared as declared; different unknown labels are incompatible. Empirical comparisons
ignore irrelevant fitting controls; fitted comparisons require compatible component/floor/
fit settings after physical-unit conversion. Tail, slice, refinement and support definitions
must agree. UI widths are explicitly normalized to each channel's own period.

Shared phase and independent-center/offset coordinates are channel-local. Their cross-channel
differences are deliberately unavailable: neither unknown synchronization nor a simultaneous
capture declaration triggers alignment, delay estimation or synchronized skew. Within-channel
offsets retain their shared-phase reference and are exported separately from full width and
symmetric shared-axis width. Fitted and empirical rows are never merged.

Results are bound to both full arrays, capture metadata and settings by SHA256. Replacement,
clear or a measurement-setting change invalidates only that channel. Late worker results
are discarded if source/settings changed. Current comparison/export excludes stale results.

## Verification and limitations

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_channel_analysis.py tests/test_numerical_channels.py tests/test_eye_height.py tests/test_eye_width.py tests/test_shared_phase.py tests/test_eye_timing.py tests/test_amplitude_metrics.py tests/test_run_io.py tests/test_waveform.py -q
```

The validation report and final example directory pointers are saved under
`runs/two_channel_part2`. Tests cover direct pipeline agreement, continuous and segmented
data, no artificial joins, missing levels, sparse slices, fit failure, independent failure,
invalidation, units, compatibility and null exports. The 512-symbol controlled unit fixture
uses explicitly declared 0.1 tails/minimum tail support 1 for a small test; accepted regression
targets/tolerances are unchanged. The 6,144-symbol demonstration uses the default 0.01 tails
and default support thresholds.

Nominal clock and level declarations are user inputs; there is no clock recovery, blind
level estimation, transmitted-label reconstruction, inter-channel synchronization, image
import or BER inference. Physical quantity/calibration/impedance are not inferred from unit
labels: unsupported VEC/optical moment metrics remain unavailable. Imported workspaces remain
session-only (Part 1 limitation); JSON exports preserve analysis/provenance, not a reloadable
raw-capture workspace. Imports and exports are synchronous; large files/workbooks can take
time or encounter existing workbook field-size limits. More than five million declared UIs
in one segment is rejected with a timing/unit diagnostic before allocating nominal centers.
