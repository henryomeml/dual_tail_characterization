from dataclasses import replace
from types import SimpleNamespace
import numpy as np
import pytest
from matplotlib.figure import Figure
from dual_tail_characterization.shared_phase import SharedPhaseSettings,refine_shared_phase,minimum_eye,phase_eyes
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.run_controller import RunRecord,RunController
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run


def rows(phase=1.,second_min=False):
    return [dict(eye_id=i,EH=eh,status='available',tail_support_status='supported',y_center=i+.5,lower_boundary=i+.1,upper_boundary=i+.9,common_phase_ui=phase) for i,eh in enumerate([.4,.3 if second_min else .5])]


def stub():
    return SimpleNamespace(run_id='stub',data=SimpleNamespace(waveform=object()),snapshot=SimpleNamespace(config=SimpleNamespace(levels=[0,1,2])))


def fake_evaluation(monkeypatch,proposal,closed=False,weak=False):
    import dual_tail_characterization.shared_phase as module
    def eye_rows(record,phase,settings):
        answer=rows(phase,phase>1.01)
        if closed:answer[0]['EH']=-.2
        if weak:
            for r in answer:r['tail_support_status']='weak'
        return answer
    monkeypatch.setattr(module,'phase_eyes',eye_rows)
    def evaluate(record,phase,center,settings,eyes=None):
        eyes=eye_rows(record,phase,settings)
        candidate=proposal(phase)
        value=dict(phase_ui=phase,center_eye_id=center,min_eye_id=minimum_eye(eyes),amplitude_lower=phase,amplitude_upper=phase+1,amplitude_midpoint=phase+.5,EH=eyes[center]['EH'],ell_ui=candidate-.3,r_ui=candidate+.3,EW_ui=.6,candidate_phase_ui=candidate,midpoint_residual_ui=candidate-phase,status='closed_center_eye' if closed else 'valid',reason='closed' if closed else '',population_quality='valid')
        return value,eyes
    monkeypatch.setattr(module,'evaluate_phase',evaluate)


def test_tie_selection_retained_identity_and_candidate_recomputation(monkeypatch):
    assert minimum_eye([dict(r,EH=.5) for r in reversed(rows())])==0
    fake_evaluation(monkeypatch,lambda t:1.1)
    result=refine_shared_phase(stub())
    assert result.status=='converged' and result.iteration_count==2
    assert result.center_eye_id==0 and result.final_min_eye_id==1
    assert result.minimum_eye_changes[0]['retained_center_eye_id']==0
    assert result.iterations[-1]['amplitude_midpoint']==pytest.approx(1.6)
    assert result.iterations[0]['amplitude_midpoint']==pytest.approx(1.5)
    assert result.final_midpoint_residual_ui==0
    assert {r['stage'] for r in result.eyes}=={'initial','final'}


def test_invalid_closed_weak_and_outside_candidates(monkeypatch):
    r=stub();r.data=SimpleNamespace(waveform=None)
    assert refine_shared_phase(r).status=='waveform_unavailable'
    assert refine_shared_phase(stub(),SharedPhaseSettings(initial_phase_ui=1.5)).status=='phase_outside_interval'
    fake_evaluation(monkeypatch,lambda t:1.1,closed=True)
    assert refine_shared_phase(stub()).status=='closed_center_eye'
    fake_evaluation(monkeypatch,lambda t:1.1,weak=True)
    assert refine_shared_phase(stub()).status=='inadequate_tail_support'
    fake_evaluation(monkeypatch,lambda t:1.6)
    result=refine_shared_phase(stub());assert result.status=='phase_outside_interval'
    assert result.final_phase_ui==1. and result.iteration_count==0


def test_limit_two_cycle_and_no_false_convergence(monkeypatch):
    fake_evaluation(monkeypatch,lambda t:t+.01)
    result=refine_shared_phase(stub(),SharedPhaseSettings(max_iterations=2))
    assert result.status=='iteration_limit' and result.iteration_count==2
    assert {r['stage'] for r in result.eyes}=={'initial','last_unconverged'}
    fake_evaluation(monkeypatch,lambda t:1.1 if t<1.05 else 1.)
    result=refine_shared_phase(stub());assert result.status=='two_cycle'
    fake_evaluation(monkeypatch,lambda t:1.01 if t<1.005 else 1.)
    result=refine_shared_phase(stub(),SharedPhaseSettings(phase_tolerance_ui=.02,amplitude_midpoint_tolerance=1e-8))
    assert result.status=='two_cycle'


def waveform_record(n=2048):
    raw=clear_preset().to_dict();raw['base'].update(n_symbols=n,samples_per_ui=32)
    for r,s in zip(raw['levels'],[.045,.07,.07,.045]):r['sigma']=s
    snapshot=ExperimentConfig.parse(raw)
    return RunRecord('shared-test','t',snapshot,PlotSettings(time_bins_per_ui=16,max_traces=10),'','complete','test',data=generate_experiment(snapshot))


def test_actual_saved_waveform_display_invariance_and_fresh_residual():
    record=waveform_record();before=record.data.waveform.final.copy();settings=SharedPhaseSettings(min_tail_observations=1)
    result=refine_shared_phase(record,settings)
    assert result.status=='converged'
    last=result.iterations[-1]
    assert abs(last['phase_change_ui'])<=settings.phase_tolerance_ui
    assert abs(last['amplitude_midpoint_change'])<=result.amplitude_tolerance_absolute
    assert abs(last['midpoint_residual_ui'])<=settings.phase_tolerance_ui
    fresh=phase_eyes(record,result.final_phase_ui,settings)
    center=next(r for r in fresh if r['eye_id']==result.center_eye_id)
    assert center['lower_boundary']==last['amplitude_lower'] and center['upper_boundary']==last['amplitude_upper']
    unrelated=SimpleNamespace(rows=[dict(eye_id=result.center_eye_id,estimate_type='fitted',closure_status='closed',y_center=-99)])
    displayed=replace(record,plot_settings=replace(record.plot_settings,display_phase=.073),eh_result=unrelated)
    other=refine_shared_phase(displayed,settings)
    assert other==result
    record=replace(record,shared_phase_settings=settings,shared_phase_result=result)
    render_run(Figure(),record)
    np.testing.assert_array_equal(before,record.data.waveform.final)


def test_export_groups_and_worker_settings_ownership(tmp_path):
    from dual_tail_characterization.experiment_export import export_run
    from openpyxl import load_workbook
    record=waveform_record();settings=SharedPhaseSettings(min_tail_observations=1);result=refine_shared_phase(record,settings)
    record=replace(record,shared_phase_settings=settings,shared_phase_result=result,output_directory=str(tmp_path))
    export_run(record)
    book=load_workbook(tmp_path/'validation_results.xlsx',read_only=True)
    assert {'Shared_Phase_Settings','Shared_Phase_Iterations','Shared_Phase_Eyes'}<=set(book.sheetnames);book.close()
    assert (tmp_path/'shared_phase_diagnostics.png').exists()
    assert (tmp_path/'shared_phase_analysis.json').exists()
    controller=RunController();controller.records[record.run_id]=record;controller.selected_id=record.run_id
    controller.set_shared_phase_settings(record.run_id,replace(settings,initial_phase_ui=1.02))
    assert controller.records[record.run_id].shared_phase_result is None
    controller.accept((record.run_id,record.token,'shared_phase',result))
    assert controller.records[record.run_id].shared_phase_result is None
    controller.close()


@pytest.mark.parametrize('kw',[dict(phase_tolerance_ui=0),dict(amplitude_midpoint_tolerance=-1),dict(max_iterations=0),dict(max_iterations=1.2),dict(alpha_left=.5),dict(min_tail_observations=0),dict(max_exclusion_rate=2)])
def test_invalid_settings(kw):
    with pytest.raises(ValueError):SharedPhaseSettings(**kw)



def test_evaluator_population_quality_failures(monkeypatch):
    import dual_tail_characterization.shared_phase as module
    settings=SharedPhaseSettings();r=stub();r.snapshot.config.amplitude_unit='V'
    eye=dict(rows()[0],lower_sample_count=4000,upper_sample_count=4000,lower_N_alpha=40.,upper_N_alpha=40.)
    timing=dict(estimate_type='empirical',ell_ui=.7,r_ui=1.3,EW_full_ui=.6,left_eligible=4000,right_eligible=4000,left_accepted=4000,right_accepted=4000,left_exclusion_rate=0.,right_exclusion_rate=0.,left_N_alpha=40.,right_N_alpha=40.,tail_support_status='supported',population_quality='within threshold',status='available')
    monkeypatch.setattr(module,'analyze_width',lambda *a,**k:SimpleNamespace(rows=[timing]))
    value,_=module.evaluate_phase(r,1.,0,settings,[eye]);assert value['status']=='valid'
    timing['left_exclusion_rate']=.02
    value,_=module.evaluate_phase(r,1.,0,settings,[eye]);assert value['status']=='unacceptable_crossing_exclusions'
    timing['left_exclusion_rate']=0.;timing['tail_support_status']='weak'
    value,_=module.evaluate_phase(r,1.,0,settings,[eye]);assert value['status']=='inadequate_tail_support'
    value,_=module.evaluate_phase(r,1.,0,settings,[dict(eye,EH=-.2)])
    assert value['status']=='closed_center_eye' and value['EH']==-.2
    monkeypatch.setattr(module,'phase_eyes',lambda *a:[dict(eye,EH=None,status='unavailable')])
    assert refine_shared_phase(r).status=='missing_valid_boundaries'
