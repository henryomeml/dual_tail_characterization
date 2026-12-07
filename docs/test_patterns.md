# Test Pattern sources and verification

The symbol source is independent of waveform shaping and amplitudes. The source
returns ordered **level IDs**; the existing level table maps them to amplitudes.
No pattern selection resets lane means, endpoint sigmas, kappa or midpoint shifts.
New GUI runs still start with sigma 0.02 and kappa 10. Saved inputs retain their
values. Plot smoothing remains a display-only option.

## Repository inventory

Before this change, Config supported Random and Explicit Sequence; the GUI had
random/explicit selection and a PAM2 alternating preset implemented as explicit
IDs. The continuous-filter and shared-endpoint generators each selected their
symbols internally. There was no standard PRBSQ/SSPRQ/JP03 generator or verified
vector fixture. Existing table CSV importers edited configuration tables; they
were not symbol-pattern importers. These paths and their tests are retained.

## Available named profiles and references

The following are verified **reference profiles**, not compliance certification.
Public IEEE review/contribution references are identified by their actual draft
revision and date rather than being presented as the latest normative text.

| Selector | Exact profile | Verification/reference |
|---|---|---|
| PRBS13Q | 8191 symbols. Non-inverted new-feedback output of PRBS13; seed `0000010101011`, S0 first. Pair consecutive output bits, first MSB. Gray map 00/01/10/11 to 0/1/3/2. No precoding. | IEEE P802.3bs D1.1 final comments, 12 January 2016, comment 72, draft 120.5.10.2.3; complete 46-symbol example. Also checked against Hidaka's October 2016 transition example and Lusted's September 2022 training table. |
| PRBS31Q | 2147483647 symbols. Invert each PRBS31 new-feedback output bit before the same pairing/Gray mapping. Seed all ones, S0 first. No precoding. | Palkert/Gupta, September 2016, comment 552, slides 5–7, 50-symbol vector plus construction example. |
| JP03A | Repeat `[0,3]`, period 2 symbols. | Keysight 5992-0527, page 7, IEEE 802.3-2014 94.2.9.1 reference; cross-checked against Anritsu PAM4 pattern table. |
| JP03B | Repeat `[0,3]` fifteen times, then `[3,0]` sixteen times; period 62 symbols. | Keysight 5992-0527, page 7, IEEE 802.3-2014 94.2.9.2 reference; literal 62-symbol vector checked against Anritsu. |
| Linearity (legacy 160 UI) | `[0,1,2,3,0,3,0,3,2,1]`, each held for 16 symbols. | Anritsu MP1900A application note, PDF page 14, PAM4 Test Patterns table. Explicitly the legacy transmitter-linearity profile; the note distinguishes newer tests using PRBS13Q. |
| Square Wave (8 high / 8 low) | Eight symbols at ID 3, then eight at ID 0; period 16. | Anritsu application note, PDF page 14, Square entry. IEEE 3dk contribution Table 999-9 also identifies the eight-threes/eight-zeros profile. |

Instrument PDFs are identified by document title/number and table/page; a revision
number is not printed in the retrieved Anritsu note. Sources were checked on
5 November 2026. The generator convention is fully specified in output metadata,
including initial state, taps, inversion, bit mapping, offset and capture length.
PRBS13 feedback is S0 XOR S1 XOR S11 XOR S12; PRBS31 is S27 XOR S30. On each bit
clock, the new feedback becomes S0 and prior Si becomes S(i+1); emit that new
feedback (inverted only for PRBS31). The published vectors test order/mapping,
not merely the polynomial or period. Two bit clocks form each PAM symbol.

References:

- [IEEE P802.3bs D1.1 final comment 72](https://www.ieee802.org/3/bs/comments/P802d3bs_D1p1_comments_final_Cl.pdf)
- [IEEE Hidaka, October 2016, Specific Transitions in PRBS13Q](https://www.ieee802.org/3/bs/public/adhoc/elect/17Oct_16/hidaka_01_101716_elect.pdf)
- [IEEE Lusted, September 2022, training pattern table](https://www.ieee802.org/3/df/public/22_09/lusted_3df_01_2209.pdf)
- [IEEE Palkert/Gupta PRBS31Q example, September 2016](https://www.ieee802.org/3/bs/public/16_09/palkert_3bs_01_0916.pdf)
- [Keysight PAM-4 Design Challenges, 5992-0527](https://www.keysight.com/us/en/assets/7018-04746/application-notes/5992-0527.pdf)
- [Anritsu High-Speed PAM Signal Generation and BER Measurements](https://dl.cdn-anritsu.com/en-en/test-measurement/files/Application-Notes/Application-Note/mp1900a-pam-ber-ef1000.pdf)
- [IEEE 3dk, December 2023, Table 999-9](https://www.ieee802.org/3/dk/public/2312/3dk_tan_2312_1.pdf)

## Unavailable

SSPRQ is visible but unavailable, with a reason and explicit-import fallback.
The [Anslow April 2016 contribution](https://www.ieee802.org/3/bs/public/adhoc/smf/16_04_19/anslow_01_0416_smf.pdf)
contains different 32766- and 65535-symbol proposals. It is not enough to name a
current default profile without validating its intended revision and independent
sequence file. Neither proposal is silently substituted for SSPRQ. Selecting the
unavailable entry reports the reason and prevents generation.

## Custom and legacy sources

Random retains the configured probabilities and simulator seed. Offset is zero
only; a seed defines the capture, rather than promising arbitrary IID seeking.
Legacy saved Random/Explicit configurations remain unchanged. Explicit import
accepts JSON lists, plain integer IDs separated by whitespace/commas, or CSV with
a `level_id` column (including exported pattern_symbols.csv). It sets the requested
count to the imported length; level/lane inputs remain intact. Custom Square Wave
uses selected high/low IDs and positive **integer symbol-UI dwell** values. Custom
Linearity uses editable JSON level-order and integer-dwell lists. These custom
profiles remain available for PAM2/NRZ and other PAM-n orders.

Named profiles require exactly four levels. Independent-lane mode disables ordered
patterns; sampled lane weights do not represent an ordered history. Its export
explicitly reports ordered pattern statistics unavailable. Converting a shared run
to an independent copy drops the ordered pattern deliberately, with the existing
confirmation explaining the model conversion.

## Boundaries, offsets and memory

Pattern start offset is in **symbols**, independent of eye-display offset in UI.
Periodic sources support offsets through 2^63-1 and wrap only at their true source
period. PRBS uses GF(2) matrix squaring to jump ahead in O(degree^2 log offset),
then streams only the requested symbols plus guard/context symbols. No full
PRBS31Q allocation is performed. Custom dwell-defined periods are limited to
2^31-1 symbols to keep integer indexing safe; dwell UI must be integral because
the pattern module produces whole symbols.

Option 2 uses the actual previous/next source symbols as endpoint contexts,
including neighbors beyond a partial capture. The filtered continuous model
obtains all required shaping/channel guards from the same source. Option 1 needs
no extra realized endpoints outside its retained interval. Guards are exported
separately and never included in retained level/transition counts. No artificial
last-retained-to-first-retained join is counted. Finite non-repeating explicit
sources use actual supplied neighbors where present, with documented constant
extension only outside the supplied source; no period is invented.

Capture metadata distinguishes partial captures, one full period, repeated full
periods and full periods plus a remainder. A short PRBS31Q capture is always labeled
partial. Counts sum to N symbols and N-1 retained transitions. Unobserved lanes
are explicitly marked, never filled or rebalanced. Raw histogram counts remain
separate from rendering. Shared endpoint continuity and common clock alignment
are unchanged. Pre-generation history lane endpoint cells show nominal references;
actual context mixtures are available in the generated validation tables.

## GUI and CLI

Run `run_gui.bat`, then General → Test Pattern settings / import, or select the
Test Pattern configuration section. Settings include source/profile, symbol offset,
state, custom dwells and explicit repeat. Requested length is General → Symbols.
Generate and inspect Validation tables → Pattern metadata / ordered symbols /
level counts / transition matrix / lane counts. Pattern metadata includes a short
preview and available 1UI/2UI trace counts. Changing source marks stored results
stale; replotting does not regenerate. Export selected still uses its immutable
snapshot, not current edits.

```powershell
.\.venv\Scripts\python.exe -m dual_tail_characterization.cli --list-patterns
.\.venv\Scripts\python.exe -m dual_tail_characterization.cli --test-pattern PRBS13Q --symbols 2000 --pattern-offset 8188 --output runs\prbs13q
.\.venv\Scripts\python.exe -m dual_tail_characterization.cli --test-pattern PRBS31Q --symbols 2000 --pattern-offset 1000000000 --output runs\prbs31q
.\.venv\Scripts\python.exe -m dual_tail_characterization.cli --experiment-config runs\prbs13q\gui_config.json --output runs\pattern_replay
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\pattern_gui_smoke.py
```

`--pattern-json` accepts a backend settings JSON; `--test-pattern` uses catalog IDs
listed by --list-patterns. Legacy --config/--examples and CLI exports are retained.
Pattern runs export gui_config.json as the complete authoritative replay input;
config.json holds the effective base waveform config with retained explicit symbols.
The exact state/offset/profile settings and SHA-256 of retained little-endian int64
symbol IDs are recorded in pattern_metadata.csv and the workbook. NPZ includes the
retained symbols, source neighbors and complete experiment snapshot. There remains
one validation_results.xlsx per run, containing all existing and new CSV tables.
