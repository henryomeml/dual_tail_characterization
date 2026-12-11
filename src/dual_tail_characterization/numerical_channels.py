"""Numerical capture import and sample-density display; no fitted measurements."""
from dataclasses import dataclass
from pathlib import Path
import csv
import numpy as np

TIME_UNITS = {'s': 1., 'ms': 1e-3, 'us': 1e-6, 'ns': 1e-9, 'ps': 1e-12}
RATE_UNITS = {'Baud': 1., 'kBaud': 1e3, 'MBaud': 1e6, 'GBaud': 1e9}
STRUCTURES = ('Continuous waveform', 'Captured 1UI segments', 'Captured 2UI segments')


@dataclass(frozen=True)
class NumericalTable:
    path: str
    columns: tuple
    rows: tuple
    line_numbers: tuple


def read_table(path, delimiter='auto', header=True):
    """Read without discarding blank/malformed rows or guessing numerical columns."""
    with open(path, encoding='utf-8-sig', newline='') as stream:
        text = stream.read()
    if not text.strip():
        raise ValueError('The file is empty.')
    if delimiter == 'auto':
        try:
            delimiter = csv.Sniffer().sniff(text[:65536], delimiters=',;\t|').delimiter
        except csv.Error:
            # Sniffer can reject malformed rows. Still parse the header delimiter
            # so a ragged CSV cannot masquerade as a one-column text file.
            first = text.splitlines()[0]
            candidates = [d for d in ',;\t|' if d in first]
            delimiter = max(candidates, key=first.count) if candidates else 'whitespace'
    if delimiter == 'whitespace':
        rows = [line.split() for line in text.splitlines()]
    else:
        rows = list(csv.reader(text.splitlines(), delimiter=delimiter, strict=True))
    width = len(rows[0])
    if not width:
        raise ValueError('Line 1 is empty.')
    for n, row in enumerate(rows, 1):
        if len(row) != width:
            raise ValueError(f'Line {n}: expected {width} fields, found {len(row)}.')
    columns = tuple(rows.pop(0)) if header else tuple(f'Column {i+1}' for i in range(width))
    if any(not c.strip() for c in columns) or len(set(columns)) != width:
        raise ValueError('Column names must be nonempty and unique.')
    if not rows:
        raise ValueError('No sample rows.')
    return NumericalTable(str(Path(path).resolve()), columns, tuple(map(tuple, rows)),
                          tuple(range(2 if header else 1, len(rows)+(2 if header else 1))))


@dataclass(frozen=True)
class Capture:
    name: str
    wavelength_label: str
    wavelength_nm: float | None
    source: str
    columns: tuple
    amplitude_unit: str
    time_unit: str
    structure: str
    time_basis: str
    symbol_period_s: float
    pam_order: int
    reference_ui: float
    time: np.ndarray
    amplitude: np.ndarray
    segments: tuple
    segment_labels: tuple


def positive(value, label):
    try:
        number = float(value)
    except (ValueError, TypeError):
        raise ValueError(f'{label} must be a finite positive number.') from None
    if not np.isfinite(number) or number <= 0:
        raise ValueError(f'{label} must be a finite positive number.')
    return number


def build_capture(table, *, amplitude_column, time_column=None, segment_column=None,
                  name='Channel', wavelength_label='', wavelength_nm=None,
                  amplitude_unit='V', time_unit='s', structure='Continuous waveform',
                  time_basis='Local to each segment', symbol_period_s=None, pam_order=4,
                  reference_ui=0., sample_interval=None, sample_rate_hz=None):
    period = positive(symbol_period_s, 'Symbol period')
    if structure not in STRUCTURES or time_unit not in TIME_UNITS:
        raise ValueError('Choose a capture structure and a supported time unit.')
    if time_basis not in ('Local to each segment', 'Acquisition time base'):
        raise ValueError('Choose a segment time basis.')
    if not name.strip() or not amplitude_unit.strip():
        raise ValueError('Channel name and amplitude unit are required.')
    try:
        order = int(pam_order)
        if float(pam_order) != order or order < 2:
            raise ValueError()
        reference = float(reference_ui)
        if not np.isfinite(reference):
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise ValueError('PAM order must be an integer >= 2; phase must be finite.') from None
    wavelength = None if wavelength_nm in (None, '') else positive(wavelength_nm, 'Wavelength (nm)')
    selected = [c for c in (amplitude_column, time_column, segment_column) if c is not None]
    if amplitude_column is None or len(set(selected)) != len(selected):
        raise ValueError('Select distinct amplitude, time and segment columns.')
    if any(c not in table.columns for c in selected):
        raise ValueError('Selected column is missing.')
    def numerical(column):
        idx = table.columns.index(column)
        values = []
        for line, row in zip(table.line_numbers, table.rows):
            try:
                value = float(row[idx])
                if not np.isfinite(value):
                    raise ValueError()
            except ValueError:
                raise ValueError(f'Line {line}, {column}: expected a finite numerical value.') from None
            values.append(value)
        return np.asarray(values)
    amp = numerical(amplitude_column)
    labels = numerical(segment_column) if segment_column is not None else np.zeros(len(amp))
    boundaries = np.r_[0, np.flatnonzero(labels[1:] != labels[:-1])+1, len(amp)]
    spans = tuple(zip(map(int, boundaries[:-1]), map(int, boundaries[1:])))
    ids = tuple(float(labels[start]) for start, _ in spans)
    if len(set(ids)) != len(ids):
        raise ValueError('Segment identifiers must occupy contiguous blocks; rows are not sorted or combined.')
    if structure == STRUCTURES[0] and len(spans) != 1:
        raise ValueError('Continuous waveform requires one chronological record, not multiple segments.')
    if time_column is not None:
        time = numerical(time_column)
    else:
        if (sample_interval in (None, '')) == (sample_rate_hz in (None, '')):
            raise ValueError('Without time, supply exactly one sampling interval or sample rate.')
        if structure != STRUCTURES[0] and time_basis == 'Acquisition time base':
            raise ValueError('Acquisition segment times require a time column; gaps cannot be inferred.')
        step = (positive(sample_interval, 'Sampling interval') if sample_interval not in (None, '')
                else 1/positive(sample_rate_hz, 'Sample rate (Hz)')/TIME_UNITS[time_unit])
        time = np.empty(len(amp))
        for start, stop in spans:
            time[start:stop] = np.arange(stop-start)*step
    for start, stop in spans:
        delta = np.diff(time[start:stop])*TIME_UNITS[time_unit]
        if not len(delta) or np.any(delta <= 0) or not np.all(np.isfinite(delta)):
            raise ValueError(f'Segment {labels[start]:g}: need >=2 samples with strictly increasing finite time.')
        if structure != STRUCTURES[0]:
            target = period*(1 if structure == STRUCTURES[1] else 2)
            span = (time[stop-1]-time[start])*TIME_UNITS[time_unit]
            # Explicit tolerance: endpoint may be omitted by one typical sample interval.
            tolerance = max(target*1e-6, float(np.median(delta))*1.05)
            if abs(span-target) > tolerance or np.max(delta) > target/4:
                raise ValueError(f'Segment {labels[start]:g}: span {span/period:.6g} UI conflicts with '
                                 f'{target/period:g}UI (one-sample endpoint allowance; >=4 intervals/UI required).')
    time.flags.writeable = False
    amp.flags.writeable = False
    return Capture(name.strip(), wavelength_label, wavelength, table.path, table.columns,
                   amplitude_unit, time_unit, structure, time_basis, period, order, reference,
                   time, amp, spans, ids)


def eye_histogram(capture, width_ui=1, bins=(256, 192)):
    """All original samples; no interpolation, alignment, joining, or analysis."""
    if width_ui not in (1, 2):
        raise ValueError('Eye width must be 1 or 2 UI.')
    if width_ui == 2 and capture.structure == STRUCTURES[1]:
        raise ValueError('2UI unavailable: captured 1UI segments have no declared chronological adjacency.')
    phase = np.empty(len(capture.time))
    for start, stop in capture.segments:
        time = capture.time[start:stop]*TIME_UNITS[capture.time_unit]/capture.symbol_period_s
        phase[start:stop] = time-capture.reference_ui
    if capture.structure == STRUCTURES[0]:
        phase %= 1.
        if width_ui == 2:
            # Two-period density: each sample contributes to consecutive UI positions.
            phase = np.r_[phase, phase+1]
            amplitude = np.tile(capture.amplitude, 2)
        else:
            amplitude = capture.amplitude
    elif width_ui == 1:
        phase %= 1.
        amplitude = capture.amplitude
    else:
        # Rotate an original 2UI segment, never join separate captures.
        phase %= 2.
        amplitude = capture.amplitude
    low, high = float(np.min(amplitude)), float(np.max(amplitude))
    pad = max((high-low)*.05, abs(low)*1e-6, 1e-9)
    counts, xedges, yedges = np.histogram2d(phase, amplitude, bins=bins,
                                         range=((0, width_ui), (low-pad, high+pad)))
    return counts, xedges, yedges


class ChannelStore:
    def __init__(self):
        self.channels = {'A': None, 'B': None}
        self.relationship = 'Separate or synchronization unknown'

    def replace(self, key, capture):
        if key not in self.channels or (capture is not None and not isinstance(capture, Capture)):
            raise ValueError('Expected channel A/B and a validated capture.')
        self.channels[key] = capture
