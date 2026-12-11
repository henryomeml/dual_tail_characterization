import numpy as np
import pytest
from dual_tail_characterization.numerical_channels import (
    read_table, build_capture, eye_histogram, ChannelStore, STRUCTURES)


def table(tmp_path, text):
    path = tmp_path/'capture.csv'
    path.write_text(text)
    return read_table(path)


def test_independent_continuous_replace_clear(tmp_path):
    store = ChannelStore()
    originals = []
    for key, n, dt in [('A', 129, .0625), ('B', 81, .1)]:
        t = np.arange(n)*dt
        raw = table(tmp_path, 't,v\n'+'\n'.join(f'{x},{np.sin(x)}' for x in t))
        capture = build_capture(raw, amplitude_column='v', time_column='t', symbol_period_s=1, name=key)
        store.replace(key, capture)
        originals.append(capture)
        assert eye_histogram(capture, 1)[0].sum() == n
        assert eye_histogram(capture, 2)[0].sum() == 2*n
        np.testing.assert_array_equal(capture.time, t)
        with pytest.raises(ValueError):
            capture.amplitude[0] = 10
    assert store.relationship == 'Separate or synchronization unknown'
    store.replace('A', originals[1])
    assert store.channels['B'] is originals[1]
    store.replace('A', None)
    assert store.channels['B'] is originals[1]


@pytest.mark.parametrize('width', [1, 2])
@pytest.mark.parametrize('basis', ['Local to each segment', 'Acquisition time base'])
def test_segment_boundaries_and_availability(tmp_path, width, basis):
    text = 'id,t,v\n'
    for segment in range(2):
        for t in np.arange(width*16)/16:
            text += f'{segment},{t+(segment*5 if basis.startswith("Acquisition") else 0)},{segment+t}\n'
    capture = build_capture(table(tmp_path, text), amplitude_column='v', time_column='t', segment_column='id',
                            symbol_period_s=1, structure=STRUCTURES[width], time_basis=basis)
    assert capture.segments == ((0, width*16), (width*16, width*32))
    assert eye_histogram(capture)[0].sum() == width*32
    if width == 1:
        with pytest.raises(ValueError, match='adjacency'):
            eye_histogram(capture, 2)
    else:
        assert eye_histogram(capture, 2)[0].sum() == 64


def test_amplitude_only_and_headerless(tmp_path):
    path = tmp_path/'capture.txt'
    path.write_text('0\n1\n2\n3\n')
    raw = read_table(path, header=False)
    for sampling in ({'sample_interval': .25}, {'sample_rate_hz': 4e9}):
        c = build_capture(raw, amplitude_column='Column 1', time_unit='ns', symbol_period_s=1e-9, **sampling)
        np.testing.assert_array_equal(c.time, [0, .25, .5, .75])


@pytest.mark.parametrize('text,kwargs,match', [
    ('t,v\n0,1\n0,2', {}, 'increasing'),
    ('t,v\n0,1\n1,nan', {}, 'Line 3'),
    ('t,v\n0,1\n1,x', {}, 'Line 3'),
    ('t,v\n0,1\n1,2', {'symbol_period_s':0}, 'Symbol period'),
    ('t,v\n0,1\n1,2', {'pam_order':2.5}, 'PAM order'),
    ('t,v\n0,1\n1,2', {'reference_ui':float('nan')}, 'phase'),
    ('t,v\n0,1\n1,2', {'time_column':None}, 'sampling interval'),
    ('t,v\n0,1\n.1,2', {'structure':STRUCTURES[1]}, 'span'),
    ('t,v\n0,1\n1,2', {'amplitude_column':'missing'}, 'missing'),
])
def test_invalid(tmp_path, text, kwargs, match):
    args = dict(amplitude_column='v', time_column='t', symbol_period_s=1)
    args.update(kwargs)
    with pytest.raises(ValueError, match=match):
        build_capture(table(tmp_path, text), **args)


def test_malformed_and_noncontiguous(tmp_path):
    with pytest.raises(ValueError, match='Line 3'):
        table(tmp_path, 't,v\n0,1\n1')
    raw = table(tmp_path, 'id,t,v\n0,0,0\n1,0,1\n0,1,2')
    with pytest.raises(ValueError, match='contiguous'):
        build_capture(raw, amplitude_column='v', time_column='t', segment_column='id',
                      structure=STRUCTURES[1], symbol_period_s=1)


def test_reset_requires_segment_ids(tmp_path):
    with pytest.raises(ValueError, match='increasing'):
        build_capture(table(tmp_path, 't,v\n0,0\n.5,1\n0,2\n.5,3'),
                      amplitude_column='v', time_column='t', structure=STRUCTURES[1], symbol_period_s=1)


def test_acquisition_phase_not_recentered_and_display_does_not_mutate(tmp_path):
    raw = table(tmp_path, 'id,t,v\n0,5,0\n0,5.25,1\n0,5.5,2\n0,5.75,3\n0,6,0\n0,6.25,1\n0,6.5,2\n0,6.75,3')
    c = build_capture(raw, amplitude_column='v', time_column='t', segment_column='id',
                      structure=STRUCTURES[2], time_basis='Acquisition time base', symbol_period_s=1,
                      reference_ui=.25, wavelength_nm=1550, amplitude_unit='mW')
    original = c.time.copy(), c.amplitude.copy()
    counts, x, y = eye_histogram(c, 2, bins=(8, 4))
    assert counts[3, 0] == 1  # (5 - .25) modulo 2 = .75; no segment recentering
    np.testing.assert_array_equal(c.time, original[0])
    np.testing.assert_array_equal(c.amplitude, original[1])
    assert c.amplitude_unit == 'mW' and c.wavelength_nm == 1550


def test_full_endpoint_single_segment(tmp_path):
    raw = table(tmp_path, 't,v\n0,0\n.25,1\n.5,2\n.75,3\n1,0')
    c = build_capture(raw, amplitude_column='v', time_column='t', structure=STRUCTURES[1], symbol_period_s=1)
    assert c.segments == ((0, 5),)
    assert eye_histogram(c)[0].sum() == 5
