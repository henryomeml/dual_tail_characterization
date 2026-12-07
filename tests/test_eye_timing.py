from dataclasses import replace
from types import SimpleNamespace
import numpy as np
import pytest
from test_shared_phase import waveform_record
from dual_tail_characterization.shared_phase import refine_shared_phase,SharedPhaseSettings
from dual_tail_characterization.eye_timing import geometry,compute_eye_timing,current_eye_timing,timing_tables
from dual_tail_characterization.run_controller import RunController


@pytest.fixture(scope='module')
def record():
    r=waveform_record(4096)
    sp=refine_shared_phase(r,SharedPhaseSettings(min_tail_observations=1))
    assert sp.status=='converged'
    return replace(r,shared_phase_result=sp,shared_phase_settings=sp.settings)


@pytest.mark.parametrize('ell,r,shared,open_,inside,signed',[(.2,.8,1.,True,False,-.4),(.8,.2,.5,False,False,-.6),(.2,.8,.5,True,True,.6)])
def test_signed_geometry(ell,r,shared,open_,inside,signed):
    v=geometry(ell,r,shared,1e-12)
    assert v['timing_open']==open_ and v['shared_phase_inside_opening']==inside
    assert v['signed_symmetric_width_ui']==pytest.approx(signed)
    assert v['left_margin_ui']+v['right_margin_ui']==pytest.approx(v['full_width_ui'])
    assert v['signed_symmetric_width_ui']==pytest.approx(v['full_width_ui']-2*abs(v['timing_offset_ui']))
    assert v['full_width_ps']==pytest.approx(v['full_width_ui'])
    assert v['available_symmetric_width_ui']==max(0,v['signed_symmetric_width_ui'])


def test_unavailable():
    v=geometry(None,1.,.5)
    assert v['independent_center_ui'] is None and v['timing_open'] is None
    assert v['full_width_seconds'] is None


def test_real_fixed_amplitudes_ownership_invariance(record):
    wave=record.data.waveform.final.copy();old_sp=record.shared_phase_result
    a=compute_eye_timing(record)
    b=compute_eye_timing(replace(record,plot_settings=replace(record.plot_settings,display_phase=.37),eh_result=object(),ew_result=object()))
    assert a==b and record.shared_phase_result is old_sp
    np.testing.assert_array_equal(wave,record.data.waveform.final)
    for row in a.rows:
        final=next(r for r in old_sp.eyes if r['stage']=='final' and r['eye_id']==row['eye_id'])
        assert row['decision_amplitude']==final['y_center']
        for edge in ('left','right'):
            assert row[edge+'_eligible']==row[edge+'_accepted']+sum(row[edge+'_'+reason] for reason in ('missing','ambiguous','invalid_support'))
    retained=a.rows[old_sp.center_eye_id]
    assert retained['timing_offset_ui']==pytest.approx(old_sp.final_midpoint_residual_ui,abs=1e-13)
    for v in a.skew:
        reverse=next(r for r in a.skew if r['eye_i']==v['eye_j'] and r['eye_j']==v['eye_i'])
        assert v['timing_offset_ui']==-reverse['timing_offset_ui']
    cached=replace(record,eye_timing_result=a)
    assert current_eye_timing(cached) is a
    assert current_eye_timing(replace(cached,shared_phase_settings=replace(old_sp.settings,alpha_left=.02))) is None
    assert {'Eye_Timing_Geometry','Eye_Timing_Skew'}=={t.sheet_name for t in timing_tables(a)}


def test_reject_stale_or_other_waveform(record):
    for r in [replace(record,run_id='other'),replace(record,shared_phase_result=None),replace(record,shared_phase_settings=replace(record.shared_phase_settings,alpha_right=.02)),replace(record,shared_phase_result=replace(record.shared_phase_result,source_signature='wrong'))]:
        with pytest.raises(ValueError):compute_eye_timing(r)


def test_missing_edge_and_amplitude_closed_diagnostic(record,monkeypatch):
    import dual_tail_characterization.eye_timing as module
    real=module.analyze_width
    def fail_one(source,settings):
        value=real(source,settings)
        if settings.eye_id==0:
            return SimpleNamespace(rows=[dict(next(r for r in value.rows if r['estimate_type']=='empirical'),ell_ui=None)])
        return value
    monkeypatch.setattr(module,'analyze_width',fail_one)
    result=compute_eye_timing(record)
    assert result.center_spread_ui is None and result.rows[0]['independent_center_ui'] is None
    assert any(r['timing_offset_ui'] is None for r in result.skew)
    monkeypatch.setattr(module,'analyze_width',real)
    sp=record.shared_phase_result
    closed=replace(sp,eyes=tuple(dict(r,EH=-.1) if r['eye_id']==0 and r['stage']=='final' else r for r in sp.eyes))
    result=compute_eye_timing(replace(record,shared_phase_result=closed))
    assert result.rows[0]['diagnostic_only'] and result.rows[0]['status']=='diagnostic_amplitude_closed'


def test_controller_invalidates_and_rejects_old_result(record):
    result=compute_eye_timing(record);controller=RunController()
    try:
        cached=replace(record,eye_timing_result=result);controller.records[record.run_id]=cached
        controller.set_shared_phase_settings(record.run_id,replace(record.shared_phase_settings,alpha_left=.02))
        assert controller.records[record.run_id].eye_timing_result is None
        controller.accept((record.run_id,record.token,'eye_timing',result))
        assert controller.records[record.run_id].eye_timing_result is None
    finally:controller.close()
