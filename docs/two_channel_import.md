# Two-Channel Import — Part 1

Launch the existing `run_gui.bat` in `C:\dev\codex\dual_tail_characterization`.
Choose **Two-Channel Import…** above the generator controls, or in the File menu.
The separate modeless window leaves the generator and its saved-run analyses intact.
Both channels stay visible, side by side at >=1000 window pixels and stacked below that.

## Import

For A or B choose **Load / replace…**. Set header/delimiter controls before choosing
the file. Supported delimiters: comma, tab, semicolon, pipe and whitespace. Auto detection
is available; explicit selection is recommended for ambiguous files. UTF-8 (including BOM)
is supported. Headerless columns are named Column 1, Column 2, etc.

Inspect the first eight data rows and the filename, sample count and column list.
Select amplitude and time columns explicitly. Select a numerical segment-ID column when
multiple segments occupy the table. IDs must be in contiguous blocks; neither rows nor
segments are sorted, combined or silently discarded. Blank/ragged rows are errors.
Repeated local timestamps are allowed across different segments, not within one segment.
Extra unselected columns are retained in the preview but are not numerical input channels.

For amplitude-only data select `(none)` for time and supply exactly one sampling interval
(in the selected time unit) or sample rate (Hz). Local time starts at zero for each segment.
Acquisition time-base segments require explicit timestamps because acquisition gaps cannot
be inferred from sample rate. Numerical segment IDs are required in this milestone.

Choose capture structure explicitly. Enter symbol rate or period and its unit; the
reciprocal quantity is displayed automatically. UI uses symbol rate, never bit rate.
Time units: s, ms, us, ns, ps. Amplitude units are user-declared labels (no calibration
or physical-quantity inference). Specify PAM order and a nominal folding phase in UI.
Name and optional wavelength label/numerical wavelength (nm) are stored per channel.
Click **Accept validated import**. A failed import or Cancel preserves the accepted data.
Clear removes only that channel's in-memory data, not its source file.

Example continuous CSV:

```text
time_ns,amplitude_V
0,0.1
0.015625,0.12
...
```

Example captured segments (tab/comma/other selected delimiter):

```text
segment,time_ns,amplitude_V
0,0,0.1
0,0.015625,0.12
...
1,0,2.9
1,0.015625,2.88
...
```

## Display and numerical conventions

The default channel relationship is separate/synchronization unknown. Shared acquisition
time reference must be declared explicitly and is metadata only. No alignment, correlation,
clock recovery, resampling, or cross-channel analysis occurs.

Original imported time and amplitude arrays are read-only and retain their declared units.
Waveform preview selects one segment and at most 10,000 reproducibly spaced points, never
connecting unrelated segments. Zoom/pan/Home reset are Matplotlib toolbar actions.
Density histograms use all numerical samples and separate count arrays and bin edges;
log grayscale normalization is display-only. Count intensity is not a probability or metric.

Phase = time / UI - declared reference, reduced modulo display width for captured segments.
Acquisition timestamps retain their original phase; segments are not recentered individually.
Continuous 2UI density repeats the 1UI-folded sample population in consecutive UI positions
(one contribution per position); it does not imply recovered transition traces. Captured
2UI uses the actual supplied segment population, optionally folded into 1UI. Captured 1UI
cannot display 2UI because adjacency is unavailable. This is reported in the panel.

Segment span validation allows a missing final endpoint by one typical sample interval:
absolute tolerance = max(1e-6 * target duration, 1.05 * median sample interval).
Gaps larger than target duration / 4 are rejected as too sparse for this initial display.
The time axis is never stretched. A material span mismatch is an import error.

## Reproduce fixtures and verification

```powershell
Set-Location C:\dev\codex\dual_tail_characterization
.\.venv\Scripts\python.exe scripts/two_channel_demo.py
.\.venv\Scripts\python.exe scripts/two_channel_demo.py --gui-smoke
.\.venv\Scripts\python.exe -m pytest tests/test_numerical_channels.py tests/test_waveform.py tests/test_eye_alignment.py tests/test_shared_endpoints.py tests/test_run_io.py -q
.\run_gui.bat
```

Fixtures and inspection PNGs: `runs/two_channel_import`. For channel_a/channel_b CSV,
choose continuous waveform, time column time_ns, amplitude amplitude_V, time unit ns,
symbol rate 1 GBaud. They have different sample counts/rates. For segments_1ui.txt or
segments_2ui.txt select corresponding captured structure and segment column `segment`,
with local time, ns and 1 GBaud. amplitude_only.txt uses a header and needs sampling timing.

## Scope

CSV/TXT loading is synchronous; very large files can pause the UI and require memory for
the preview table plus numerical arrays. Histogram grids are bounded; full samples remain
in memory. The channel workspace is session-only and separate from saved generated runs;
the existing Export selected action exports generator runs, not these imported channels.
Close/reopen of the import window clears that workspace. No image import, independent
channel EH/EW analysis, channel-comparison matrix, automatic clock recovery or persistence
of the imported workspace is implemented in Part 1.


## Part 2 analysis and comparison

Independent channel analysis and comparison/export are now available. See
[two_channel_analysis.md](two_channel_analysis.md) for settings, receiver-conditioned
population eligibility, shared phase, per-eye results and CSV/JSON/workbook export.
This supersedes the Part 1 analysis-only scope limitation; imported workspace
persistence and image import remain unavailable.
