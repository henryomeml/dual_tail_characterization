# Task 3: descriptive amplitude metrics

Select a saved continuous run, refine its shared phase, then use **Amplitude Metrics → Compute amplitude metrics**. The worker uses the saved run, not current generator drafts. Three tables show per-eye metrics, full-level statistics and signal summaries. The help button contains definitions and the primary normalization source.

## Populations and conventions

The module `amplitude_metrics.py` extracts exactly the final empirical EH population: one saved-waveform linearly interpolated observation at `t_s - 0.5` UI after each nominal symbol boundary, retained transmitted-symbol labels, the same valid-interval/capture mask, no guards, no trimming. Counts and both empirical tail boundaries are checked against the saved final Task 1 result. Variance divides by N (`ddof=0`), and standard deviation is its square root. The complete mixed population is used, rather than a fitted component or an inward-tail subset.

There were no existing amplitude Q, pair SNR, tail-based VEC or level-linearity formulas to replace. The existing sample/MLE variance convention is compatible with ddof=0. Existing EH/EW, Task 1 and Task 2 calculations are unchanged. No fitting, BER conversion, DJ/RJ analysis, SNDR, TDECQ or transition-time measurement is added.

For adjacent levels let `D = mean_upper - mean_lower`. **Amplitude Q** is `D/(sigma_lower+sigma_upper)`. **Pair SNR** is `D**2/(variance_lower+variance_upper)`; its dB form is `10*log10(pair_SNR)`. Both linear values are dimensionless. Invalid adjacent ordering invalidates these metrics, while signed spacing stays visible. These moment summaries do not constrain an arbitrary mixed population's tails.

**Tail-based vertical eye closure** is `vec_log_factor*log10(D/EH)` dB: factor 20 for explicit electrical-voltage metadata under a common impedance reference, factor 10 for explicit calibrated linear-optical-power metadata (including proportional photodetector voltage). Unit strings alone never choose a convention; unknown or logarithmic quantities are unavailable, using the signed final empirical full-quantile EH and recorded one-sided amplitude tail targets. It requires positive D and EH and supported tail populations. Nonpositive EH produces `closed`, not a small artificial denominator. EH greater than D produces a negative closure value and an explicit unusual-case flag.

Positive separation and exactly zero population noise produce numeric null plus `positive_infinity_zero_noise` for Q, SNR and SNR dB. No variance floor is applied. The GUI shows infinity with the reason. JSON uses standard finite numbers/null plus statuses (`allow_nan=False`); workbook numeric cells stay empty with explicit status cells. Missing observations and invalid ordering likewise retain reasons rather than invented numbers.

## Level position and linearity

Means, not medians or component positions, determine spacings. Outer span `A=mean_last-mean_first`, average spacing `A/(n-1)`, normalized spacings `R_i=D_i/average_spacing`, and **minimum normalized level spacing** `min R_i` are reported. Missing or non-increasing levels invalidate the summary; signed adjacent spacings are retained.

The separately named **endpoint-based PAM4 linearity diagnostic** uses `mid=(mu0+mu3)/2`, `E1=(mu1-mid)/A`, `E2=(mu2-mid)/A` and `min(-6E1, 6E2, 2+6E1, 2-6E2)`. Its ideal value is one. It is not interchangeable with minimum normalized spacing: means `[0,0.9,2.1,3]` give 0.9 and 0.8, respectively.

The normalization was checked against the [IEEE P802.3bs task-force contribution by Healey, March 2016](https://www.ieee802.org/3/bs/public/16_03/healey_3bs_02_0316.pdf), proposed transmitter-linearity and mean-level subclauses. Substitution `ES1=-2E1`, `ES2=2E2` gives the same four-term expression. This primary contribution uses PRBS13Q, with one central captured sample per UI. Our configured patterns and refined-phase linear interpolation do not implement that measurement procedure. Consequently, the metric is descriptive and is not labeled standardized RLM or assigned a compliance threshold. The contribution is not represented as a copy of the final published standard.

## Optical gate and averaging populations

Optical values require an explicit saved declaration, unit W or mW, and nonempty calibration provenance:

```json
"amplitude_calibration": {
  "quantity": "linear_optical_power",
  "calibrated": true,
  "provenance": "description of the calibrated or prescribed linear-power scale"
}
```

Set the amplitude unit and the General field **Calibrated linear optical power (W/mW): provenance** before generation. Blank provenance disables the optical declaration. Merely changing the unit label, voltage data, normalized amplitudes, dBm and rendered density never enable optical metrics. Draft edits cannot relabel an already saved run. Incompatible calibrated metadata fails validation.

Three means have separate population metadata and counts:

- Acquired-waveform mean: all saved uniform-grid vertices in `valid_interval`, guards excluded; arithmetic averaging over that acquired population.
- Phase-selected mean: all valid symbol-conditioned observations at the converged shared phase, weighted by actual observed level occurrences, rather than equally weighting the level means.
- Nominal symbol-center mean: one observation per valid symbol at common phase 1 UI. It is distinct from refined-phase power when the shared phase moves.

**OMA outer** is the difference of outer full-level means at the shared phase. **Outer-level ER** is the outer-mean ratio, with `10*log10(ER)` dB, only for strictly positive outer powers and valid ordering. A zero bottom power leaves ER unavailable. Negative observed power or negative level means invalidate optical results. Counts, windows and phase are saved. No calibrated optical-link model or standardized power measurement procedure is claimed.

## Provenance, exports and reproduction

Task 3 requires valid converged Task 1, matching settings, run ID and numerical source signature. Each result records the full Task 1 signature. Changing shared-phase controls invalidates amplitude results and pending stale worker results are rejected. Task 2 geometry is not a dependency and is preserved exactly when amplitude metrics are computed. Display changes only redraw cached data.

Exports add `Eye_Amplitude_Metrics`, `Level_Amplitude_Summary`, `Signal_Amplitude_Summary`, their CSV files and `amplitude_analysis.json`. Definitions, tail probabilities, units, source signatures, shared phase and empirical provenance accompany the tables. Existing fixed-phase empirical/fitted EH/EW remain separate. Analytic formula fixtures are separately identified; supplied fixture EH values are not claimed as measured tails.

```powershell
.\.venv\Scripts\python.exe scripts\amplitude_validation.py
.\.venv\Scripts\python.exe -m pytest tests/test_amplitude_metrics.py tests/test_eye_timing.py tests/test_shared_phase.py tests/test_eye_height.py tests/test_eye_width.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe scripts\amplitude_gui_smoke.py
```

Validation loads existing archives from `runs/eye_timing_validation/symmetric` and `runs/separated_eye_centers` (override with `--symmetric-run` and `--separated-run`); it does not simulate a new waveform. Outputs are under `runs/amplitude_validation`, including report.md, formula_fixtures.json, independent compensated-sum checks, and per-case workbooks/JSON. Finite-waveform moments are not expected to equal prescribed distribution parameters exactly.


Claim 16 correction (`tail-vec-physical-quantity-v2`): input `amplitude_quantity` selects `electrical_voltage` or `linear_optical_power`; electrical inputs also require `common_impedance_reference`. Optical inputs require `amplitude_calibration` with quantity, calibrated=true and provenance. Voltage representing calibrated optical power uses factor 10; optical OMA/power exports still require power units. The GUI General panel exposes quantity, impedance reference and calibration provenance. Exports include convention, factor, formula version and individual VEC status/reason. Waveform provenance stays immutable; a separate versioned `metric_source_signature` identifies revised derived results and invalidates old caches. Historical saved files are not reclassified or overwritten.
