# Windows GUI setup and use

Open PowerShell and run:

```powershell
cd 'C:\Users\henry\OneDrive\Documents\ChatGPT\dual_tail_characterization'
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m dual_tail_characterization.gui
```

Subsequent launches: double-click `run_gui.bat`, or run the last command.
The launcher uses only this project's `.venv`, reports a missing environment,
and pauses after startup errors. No global Python changes are required.

Use **Edit Lane Parameters…** for a modal draft of all n*n ordered lanes.
Double-click an editable cell (or select it and press F2), then type.
Enter, leaving the cell, or clicking Apply saves the pending cell edit.
Escape cancels that cell. Shared/history endpoint cells are read-only;
change them in Level Properties or the history rule editors.
Click a starting cell and Shift-click an ending cell to choose a rectangle;
Ctrl+C copies it and Ctrl+V pastes starting at the clicked cell. Read-only
columns reject paste; select only editable columns. Select multiple rows
and use Apply value to selected for a shared value in the clicked column.
CSV and complete JSON exchange operate on the draft. Apply validates the
entire draft and commits it; Cancel discards it. Preview uses validated draft
parameters. IDs remain fixed and lane disabling is explicitly unsupported.

Select `slope_mode=kappa` to edit steepness, or `slope_mode=slope` and a
positive `slope_magnitude` to solve steepness. Only one is authoritative.
The minimum slope magnitude is |delta|/[4c(1-c)], approached as kappa tends
to zero; strictly greater values are required. Kappa is limited to (0,1e6]
and c to [1e-9,1-1e-9]. Zero nominal amplitude differences cannot use slope
inversion; their connector still affects random endpoint differences.

Option 1 endpoints derive from level properties. Option 2 endpoint columns
are derived context-population summaries, not exact context-realized amplitudes; context
validation tables retain the actual observed context mixtures. Edit its
incoming/outgoing proposals and context rules in their existing sections.
The independent mode interpolates endpoint sigma profiles using the same
connector: trace_offset uses one common Gaussian draw along each realization;
sample_independent uses independent Gaussian draws at numerical sample phases.
Equal endpoint sigmas reproduce the existing independent noise models.
Continuous-filter mode rejects per-lane connector settings. Continuous lane
weights derive from the source sequence and cannot be edited independently.

Waveform changes require Generate and mark stored results stale. Visual
settings only replot stored samples. Export selected writes the selected
run's immutable snapshot, even when inputs or an open draft have changed.
`gui_config.json` contains the complete replay configuration; `config.json`
retains the existing base-generator schema. Load the former in the GUI.
Raw histogram counts and bin edges remain separate from display scaling.
Orange dotted lines indicate configured lane midpoint phases; gray dashed
lines indicate nominal clocks. Successive 2UI midpoints use each actual
transition class. Lanes are never individually recentered.

Reproduce the demonstration and checks:

```powershell
.\.venv\Scripts\python.exe scripts\lane_connector_demo.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\lane_editor_smoke.py
```

Outputs: `runs/lane_connector_demo/common` and `lane_specific`, with CSV,
JSON, NPZ, plots and validation_results.xlsx. The common case has c=.5 and
the duration-derived common kappa. The varied case changes 0->3 to kappa=12,
shift=+.04 UI and 3->0 to kappa=35, shift=-.04 UI. Seed and endpoint draws
are unchanged. `connector_comparison.png` shows nominal references; exported
eyes show continuous realizations. No empirical crossing/slope recovery,
GMM fitter, BER target, or compliance criterion is claimed. Amplitude joins
are continuous; derivatives need not be continuous. Optional sample overlays
in the lane preview are not implemented.


The lane grid extends horizontally beyond kappa. Use **Editable field** and
**Edit field** to jump directly to midpoint shift or slope controls. Alternatively,
select a lane and choose **Edit row fields…** for a scrollable form with every
input. Read-only columns are labeled. In shared/history modes, edit endpoint
means/sigmas in Level Properties or the history rule editors; independent mode
permits direct lane endpoint customization.


## NRZ / PAM2 and custom lane statistics

In General → Preset choose **NRZ / PAM2 shared endpoints** for a random binary
continuous waveform, or **NRZ / PAM2 alternating** for 0101. Press Generate.
Both support waveform and 1UI/2UI views. **PAM2 editable independent lanes**
provides four independently customizable lanes, with a 1UI pattern view.
PAM8 is also available as a preset; for another alphabet enter a level count
(2–16) and press Rebuild N levels. Edit the resulting Level Properties table.
Mode changes and reset now retain the level count; smaller alphabets also
reset out-of-range plot selections. Explicit sequences use IDs 0 through n-1.

In Edit Lane Parameters, select a lane and choose **Edit shared means/sigmas…**
to edit its underlying start/end levels for continuous shared-endpoint modes.
These changes update every lane using those levels and preserve reuse of each
realized endpoint. They remain draft changes until the main Apply button.
History context overrides continue to take precedence over configured means
and sigmas; edit those rules separately for exact history controls.

For different means/sigmas on separate lanes sharing the same level ID, use
**Create editable lane copy…**. This explicitly creates an independent-lane
draft, with uniform occurrence weights and separate start/end means/sigmas.
Use Edit row fields, or the field selector, then Apply. This population consists
of finite independent realizations, and is never joined into a continuous 2UI
waveform. Returning to a shared preset restores continuous generation.

Reproduce the small validation examples:

```powershell
.\.venv\Scripts\python.exe scripts\pam2_demo.py
```

The random NRZ, alternating NRZ and custom independent-lane examples are saved
under runs/pam2_validation, each with configuration, waveform/finite-lane NPZ,
figures, CSV tables and validation_results.xlsx. No debug mode is needed.


New GUI sessions and standard GUI presets start with amplitude sigma **0.02**
and connector kappa **10** (shared/history endpoint and independent-lane modes).
Reset lane rows uses these defaults too. Load a preset to reset existing inputs;
loading a saved customized JSON keeps its saved values. The explicitly named
Original customized PAM4 benchmark retains its original parameters, and CLI
presets and prior exported examples remain unchanged. Editable PAM4 lanes is
its lower-noise GUI starting variant; configured endpoint means are preserved.


Use **Eye Rendering** above the plot (also in Plot controls): **Raw Counts**
shows unmodified histogram bins with nearest-neighbor display; **Smooth Eye**
shows antialiased trace coverage at **2×** supersampling by default, with **4×**
optional. Changes redraw the selected stored run automatically. Smooth Eye is
not histogram-color interpolation or Gaussian blur. Raw counts, bin edges,
waveform samples and existing analysis remain unchanged. See
[smooth_eye.md](smooth_eye.md) for source eligibility, exports and comparisons.


## Test Pattern selector

General now includes a separate Test Pattern selector and settings/import link.
The Test Pattern configuration section holds profile/source details, symbol start
offset, PRBS initial state, custom dwell settings and explicit sequence import.
Pattern selection leaves prescribed level/lane inputs intact. Validation tables
include source metadata, a symbol preview, 1UI/2UI trace availability, retained
symbol/amplitude rows, level counts and the n-by-n transition matrix.

Verified profiles: PRBS13Q, PRBS31Q, JP03A, JP03B, Linearity (legacy 160 UI), and
Square Wave (8 high / 8 low). Standard named profiles require PAM4. Custom Square
Wave and Custom Linearity also support PAM2/NRZ and other orders. SSPRQ is marked
unavailable with a reason; import an independently verified explicit sequence as
fallback. Independent-lane mode cannot preserve ordered symbol history and disables
these source controls. See [test_patterns.md](test_patterns.md) for exact profiles,
authoritative verification references, limitations and Windows CLI commands.

# Fixed-phase Eye Height

The **Eye Height** tab measures every adjacent eye from the selected saved run. Its clock-relative sampling phase is independent of the display phase and renderer. Compute prescribed, empirical and fitted estimates, inspect the per-eye table, and optionally overlay the sampling slice and boundaries. See [eye_height.md](eye_height.md) for the phase convention, fitting controls, exports and reproduction commands.

The **Stress Preset** selector and **Generate and Compute EH** action run the five reproducible PAM4 amplitude stress cases. **Level Components…** edits per-level mixture weights, means and sigmas. See [eh_stress.md](eh_stress.md) for the complete workflow, sampling support, five-seed study and outputs.

The **Eye Width** tab extracts fixed-amplitude left/right crossings from the selected saved waveform. It reports signed full width, fixed-reference margins, symmetric common width, exclusions and model diagnostics. See [eye_width.md](eye_width.md) for the half-open crossing rule, EH dependency, quality thresholds and validation commands.



## Reopen a persisted run

File > Open saved run selects an exported run directory and restores its waveform, configuration, plotting settings and cached EH/EW/Tasks 1-3 analyses without generation or fitting. Embedded configuration and analysis-source signatures are checked. Numeric arrays are read-only. New exports use a separate `<original>_reloaded` directory. Remove an already-open run ID before reopening it. New exports retain typed backend validation tables in `run_data_tables.json`; older exports can restore waveform and analysis groups but may lack these original backend tables. Historical VEC caches retain their original metadata and remain unavailable/stale under the current convention until explicitly recomputed; units alone do not assign a convention.


## Two-Channel Import

Use the Two-Channel Import button or File menu for the separate numerical CSV/TXT
workspace. See [two_channel_import.md](two_channel_import.md) for preview, capture
structure, units, timing declarations, 1UI/2UI availability and verification commands.
Imported channels are not passed into the existing generator or analysis exports.


## Part 2 analysis and comparison

Independent channel analysis and comparison/export are now available. See
[two_channel_analysis.md](two_channel_analysis.md) for settings, receiver-conditioned
population eligibility, shared phase, per-eye results and CSV/JSON/workbook export.
This supersedes the Part 1 analysis-only scope limitation; imported workspace
persistence and image import remain unavailable.
