from dataclasses import replace,asdict
from types import SimpleNamespace
import json,sys
from pathlib import Path
import numpy as np
import pytest
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from test_eye_timing import record
from dual_tail_characterization.eye_timing import compute_eye_timing
from dual_tail_characterization.eye_opening_overlay import overlay_geometry,project_geometry,render_overlay


@pytest.fixture(scope='module')
def measured(record):
    return replace(record,eye_timing_result=compute_eye_timing(record))


def test_actual_geometry_source_vertices(measured):
    g=overlay_geometry(measured)
    assert g['status']=='available'
    assert all(tail==.01 for tail in g['tails'].values())
    for eye in g['eyes']:
        assert eye['status']=='open'
        low,right,up,left=eye['vertices'];ts=g['shared_phase_ui'];h=min(ts-eye['ell_ui'],eye['r_ui']-ts)
        assert low==dict(vertex='lower',time_ui=ts,amplitude=eye['a_lower'])
        assert up==dict(vertex='upper',time_ui=ts,amplitude=eye['a_upper'])
        assert right['time_ui']==ts+h and left['time_ui']==ts-h
        assert right['amplitude']==left['amplitude']==eye['y_midpoint']
        assert up['amplitude']-low['amplitude']==pytest.approx(eye['signed_EH'],abs=1e-14)
        assert right['time_ui']-left['time_ui']==pytest.approx(eye['available_symmetric_width_ui'],abs=1e-14)
        assert [p['time_ui'] for p in eye['full_width_markers']]==[eye['ell_ui'],eye['r_ui']]


@pytest.mark.parametrize('change,expected',[
    ('amplitude_closed','amplitude_closed'),('timing_closed','timing_closed'),('outside','shared_phase_outside_timing_opening'),
    ('weak_amplitude','insufficient_population_support_or_exclusions'),('weak_timing','insufficient_population_support_or_exclusions'),
    ('invalid','inconsistent_or_invalid_source_geometry'),('missing','missing_valid_boundaries')])
def test_status_instead_of_diamond(monkeypatch,change,expected):
    import dual_tail_characterization.eye_opening_overlay as module
    amplitude=dict(eye_id=0,stage='final',lower_boundary=0.,upper_boundary=1.,y_center=.5,EH=1.,tail_support_status='supported',status='available')
    timing=dict(eye_id=0,ell_ui=.7,r_ui=1.3,full_width_ui=.6,available_symmetric_width_ui=.6,left_quality_status='valid',right_quality_status='valid',decision_amplitude=.5,status='available')
    if change=='amplitude_closed':amplitude.update(EH=-.1)
    if change=='timing_closed':timing.update(ell_ui=1.3,r_ui=.7)
    if change=='outside':timing.update(ell_ui=1.1,r_ui=1.4)
    if change=='weak_amplitude':amplitude['tail_support_status']='weak'
    if change=='weak_timing':timing['right_quality_status']='inadequate tail support'
    if change=='invalid':amplitude['status']='unavailable'
    if change=='missing':timing['ell_ui']=None
    s=SimpleNamespace(alpha_lower=.01,alpha_upper=.01,alpha_left=.01,alpha_right=.01)
    monkeypatch.setattr(module,'current_shared_phase',lambda r:SimpleNamespace(status='converged',final_phase_ui=1.,eyes=[amplitude],settings=s))
    monkeypatch.setattr(module,'current_eye_timing',lambda r:SimpleNamespace(rows=[timing],task1_signature='test',waveform_signature='test'))
    result=overlay_geometry(SimpleNamespace(run_id='test',snapshot=SimpleNamespace(config=SimpleNamespace(amplitude_unit='V'))))
    assert result['eyes'][0]['status']==expected and result['eyes'][0]['vertices']==[]


def test_rendering_projection_and_raw_counts_invariant(measured):
    baseline=asdict(measured.shared_phase_result),asdict(measured.eye_timing_result)
    original=measured.data.waveform.final.copy();g=overlay_geometry(measured);projected=project_geometry(g,.073)
    for source,row in zip(g['eyes'],projected['eyes']):
        for a,b in zip(source['vertices']+source['full_width_markers'],row['vertices']+row['full_width_markers']):
            assert b['display_time_ui']==a['time_ui']-.073 and b['time_ui']==a['time_ui']
    arrays=[]
    for schematic,normalization,offset in [(False,'log',0),(False,'linear',0),(True,'log',.073)]:
        f=Figure(figsize=(7.5,5.8));FigureCanvasAgg(f)
        result=render_overlay(f,measured,replace(measured.plot_settings,normalization=normalization,display_phase=offset),schematic=schematic)
        if result:arrays.append(result)
        if schematic:assert not f.axes[0].images
        for row in g['eyes']:
            line=next(line for line in f.axes[0].lines if line.get_gid()==f"diamond_eye_{row['eye_id']}")
            expected=[v['time_ui']-offset for v in row['vertices']]
            np.testing.assert_array_equal(line.get_xdata(),expected+[expected[0]])
            for point in row['full_width_markers']:
                marker=next(line for line in f.axes[0].lines if line.get_gid()==f"full_{point['edge']}_eye_{row['eye_id']}")
                assert marker.get_xdata()[0]==point['time_ui']-offset
        f.clear()
    for key in arrays[0]:np.testing.assert_array_equal(arrays[0][key],arrays[1][key])
    assert baseline==(asdict(measured.shared_phase_result),asdict(measured.eye_timing_result))
    np.testing.assert_array_equal(original,measured.data.waveform.final)
    assert overlay_geometry(measured)==g
    json.dumps(g,allow_nan=False)


def test_stale_results_do_not_draw(measured):
    assert overlay_geometry(replace(measured,shared_phase_result=None))['status']=='unavailable'
    assert overlay_geometry(replace(measured,shared_phase_settings=replace(measured.shared_phase_settings,alpha_left=.02)))['status']=='unavailable'
    failed=replace(measured,shared_phase_result=replace(measured.shared_phase_result,status='closed_center_eye',reason='selected center eye is closed'))
    assert 'closed_center_eye' in overlay_geometry(failed)['reason']


def test_existing_mixture_fixture_at_one_percent():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
    from dual_tail_overlay_validation import mixture_check
    result=mixture_check()
    assert result['alpha']==.01 and abs(result['upper_tail_probability']-.01)<1e-12 and abs(result['lower_tail_probability']-.01)<1e-12
    assert result['weights']==[.65,.35] and result['means']==[.25,.5]
