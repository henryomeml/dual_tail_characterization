# Known +0.01 UI Channel B fixture

This controlled fixture is separate from general-purpose delay estimation. It extends
the existing larger two-channel demo, retaining its PAM4 levels, 100 ps UI, seed 123,
and 0.02 V endpoint sigma. It evaluates one realized continuous connector model at
`t` for A and `t - 0.01 UI` for B. B is delayed by exactly +1 ps in the construction.
No second sequence/noise draw, timestamp-only shift, circular roll, waveform alignment,
or independent centering is used.

## Reproduce

```powershell
Set-Location C:\dev\codex\dual_tail_characterization
.\.venv\Scripts\python.exe scripts/two_channel_analysis_demo.py --delay-pair-only --delay-pair-gui --output-dir runs/two_channel_delay
.\run_gui.bat
```

The default demo also generates the pair in its output directory; `--delay-pair-only`
skips the previous V/mV example. `--delay-pair-gui` verifies the existing separate GUI
views without aligning them, and saves their figures. Full source realization,
configuration, file hashes and validation are retained under:

`runs/two_channel_delay/delay_0p01UI`

Files include `known_pam4_A.csv`, `known_pam4_B_delay_0p01UI.csv`, the diagnostic
`delay_transition.png/.pdf/.svg`, `eye_A_common_folding.png`, `eye_B_common_folding.png`,
`fixture_reference_positions.csv`, `fixture_validation.json`, `source_realization.npz`,
and `VALIDATION_REPORT.md`. Timestamped comparison CSV/JSON/XLSX exports are beneath
`comparison_exports`. CSVs have 786,433 samples each; both timestamp columns are identical.

## Exact GUI settings

Open Two-Channel Import. Use Load / replace for A and B and choose the corresponding CSV.

| Import control | Both channels |
|---|---|
| Header / delimiter | Header present; comma (or auto) |
| Amplitude | amplitude_V |
| Time | time_ns |
| Segment ID | (none) |
| Amplitude unit | V |
| Time unit | ns |
| Capture structure | Continuous waveform |
| Sampling interval / sample rate | Blank: timestamps are supplied |
| Authoritative timing | Symbol period |
| Symbol period value / unit | 100 / ps |
| Equivalent symbol rate | 10 GBaud |
| PAM order | 4 |
| Nominal folding phase offset | 0 UI for **both** |

Do not choose Captured 2UI segments: these files are continuous captures. Choose the
2UI eye view after import. Do not enter the imposed delay as B's display/folding reference:
that would compensate the shift being demonstrated.

Declare **Simultaneous capture with a shared time reference**. The companion fixture JSON
records the known imposed B delay; this declaration does not enable any automatic delay
estimation in the general GUI.

Both analysis settings: nominal levels `[0,1,2,3]`, empirical method, initial common phase
1 UI, all amplitude/timing tails 0.01, and other defaults. Click Analyze both, then
Channel Comparison. The expected independently refined shared phases are approximately
A = 0.999932183240 UI and B = 1.009876479562 UI. Their principal signed difference is
+0.009944296322 UI; the known continuous translation remains +0.010000000000 UI.
The small discrepancy is sampled interpolation/refinement error, not removal of the delay.

The GUI keeps raw eye folding offsets at zero and draws each channel's refined slice in
that common frame. It does not subtract each independently calculated center. In the
transition diagnostic, both traces also use one common A-crossing x-origin; solid A and
dashed B visibly cross 1.5 V 0.01 UI apart in the underlying continuous model. Saved sample
markers show why interpolation can yield a slightly different measured separation.

## Export and interpretation

Click Export comparison and choose a fresh output root. The exporter creates a new
UTC-timestamped directory, keeping the earlier reference exports. It writes the usual
comparison CSV/JSON/workbook with per-channel results and metadata. Keep the fixture JSON
and `fixture_reference_positions.csv` alongside any manually created GUI export: they
identify the imposed delay and controlled-reference checks.

The general comparison still refuses inter-channel phase/center subtraction, including
when simultaneous capture is declared. For the deliberately known pair only,
`fixture_reference_positions.csv` separately gives fixed-section left/right boundaries,
centers, widths, and signed phase-wrapped B-minus-A differences. This fixture-specific
verification is not presented as a validated general delay estimator.

Independent phase refinement should follow the delay. Full EW should remain approximately
unchanged. EH should remain approximately unchanged at corresponding phases (`t_B=t_A+0.01 UI`)
and at the independently refined phases. No EH/EW difference is forced to be nonzero.
See the validation report for measured residuals and conservative analytic sampling bounds.
Matched receiver decisions and sample/event IDs are checked. Common interior support removes
capture-endpoint population differences; observed residuals are attributed to finite sampling,
linear interpolation, and resulting small refined-slice/amplitude-section changes.

## Implementation/verification

The accepted waveform generator, EH/EW equations and regression tolerances are unchanged.
A fixture-only evaluator uses the realized shared endpoints and accepted normalized logistic
weight, checking reconstruction against generator samples before evaluating shifted times.
The imported-data adapter uses equivalent searchsorted interval indexing and one private
writable interpolation buffer; imported samples stay read-only. These avoid full-record scans
and repeated NumPy copies without changing selected vertices or numerical measurements.
Both earlier implementations are backed up under `runs/two_channel_delay`.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_timing_delay_fixture.py tests/test_channel_analysis.py tests/test_numerical_channels.py tests/test_eye_height.py tests/test_eye_width.py tests/test_shared_phase.py tests/test_eye_timing.py tests/test_waveform.py -q
```
