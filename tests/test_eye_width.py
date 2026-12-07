from dataclasses import replace
import json,csv
import numpy as np
import pytest
from scipy.stats import norm
from scipy.optimize import brentq
from matplotlib.figure import Figure
from dual_tail_characterization.eye_width import EWSettings,analyze_crossing_populations,analyze_width,crossing_in_segment,saved_segment,measures,eh_signature
from dual_tail_characterization.eye_height import EHSettings,EHResult,analyze_run
from dual_tail_characterization.level_analysis import Components
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.run_controller import RunRecord,RunController
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run


def waveform_record(s=32,n=128,constant=False):
    raw=clear_preset(n=2).to_dict();raw['base'].update(samples_per_ui=s,n_symbols=n,symbol_mode='explicit',sequence=[0 if constant else k%2 for k in range(n)])
    for row in raw['levels']:row['sigma']=0.
    snapshot=ExperimentConfig.parse(raw)
    from dual_tail_characterization.lane_parameters import LaneDraft
    draft=LaneDraft(snapshot)
    for row in draft.rows:row['phase_shift']=.07 if row['start']==0 else -.04
    snapshot=draft.apply()
    return RunRecord('ew-test','t',snapshot,PlotSettings(time_bins_per_ui=min(16,s),max_traces=10,lane_end=1),'runs/ew-test','complete','test',data=generate_experiment(snapshot))


def test_gaussian_inward_tails_unequal_targets_and_unit_identity():
    refs=(Components([1],[.5],[.015]),Components([1],[1.5],[.04]))
    s=EWSettings(alpha_left=.023,alpha_right=.007,amplitude_source='manual',manual_amplitude=1.5,reference_phase_ui=1.7)
    rng=np.random.default_rng(123);result=analyze_crossing_populations(rng.normal(.5,.015,4000),rng.normal(1.5,.04,4000),s,run_id='direct',eye_id=0,amplitude=1.5,period=100e-12,references=refs)
    row=result.rows[0];ell=.5+norm.isf(s.alpha_left)*.015;r=1.5+norm.ppf(s.alpha_right)*.04
    assert row['ell_ui']==pytest.approx(ell,abs=1e-12);assert row['r_ui']==pytest.approx(r,abs=1e-12)
    assert row['EW_full_ui']==pytest.approx(r-ell);assert row['margin_right_ui']<0
    assert row['EW_common_ui']==max(0,row['EW_full_ui']-2*abs(row['timing_center_ui']-s.reference_phase_ui))
    assert row['EW_full_seconds']==pytest.approx(row['EW_full_ui']*100e-12)
    assert row['EW_full_ps']==pytest.approx(row['EW_full_ui']*100)


def test_mixture_reference_residuals_and_closed_width():
    p=Components([.7,.3],[.45,.62],[.02,.03]);q=Components([1],[1.5],[.02]);x=np.linspace(.3,.8,100)
    s=EWSettings();row=analyze_crossing_populations(x,x+1,s,run_id='mix',eye_id=0,amplitude=.5,period=1e-10,references=(p,q)).rows[0]
    assert sum(w*norm.sf(row['ell_ui'],mu,sd) for w,mu,sd in zip(p.weights,p.means,p.sigmas))==pytest.approx(.01,abs=1e-12)
    assert norm.cdf(row['r_ui'],1.5,.02)==pytest.approx(.01,abs=1e-12)
    refs=(Components([1],[.95],[.05]),Components([1],[1.05],[.05]))
    row=analyze_crossing_populations(x,x+1,s,run_id='closed',eye_id=0,amplitude=.5,period=1,references=refs).rows[0]
    assert row['EW_full_ui']<0 and row['timing_closure_status']=='closed' and row['EW_common_ui']==0
    assert row['margin_left_ui']<0 and row['margin_right_ui']<0


def test_common_width_identity():
    for ell,r,ref in ((.4,1.6,1),(.4,1.4,.8),(1.2,.8,1),(.5,1.5,2)):
        m=measures(ell,r,ref,1e-10)
        assert m['EW_common_ui']==pytest.approx(max(0,m['EW_full_ui']-2*abs(m['timing_center_ui']-ref)))


def test_crossing_rules_and_endpoint_ownership():
    assert crossing_in_segment([0,.5,1],[0,.5,1],.5)==('accepted','one unambiguous crossing',(.5,))
    assert crossing_in_segment([0,1,2],[0,2,0],1)[0]=='ambiguous'
    assert crossing_in_segment([0,1,2,3],[0,1,1,2],1)[1]=='plateau at amplitude section'
    assert crossing_in_segment([0,1],[0,0],1)[0]=='missing'
    assert crossing_in_segment([0,.5],[0,.5],.5)[0]=='missing'
    assert crossing_in_segment([.5,1],[.5,1],.5)[2]==(.5,)


def test_independent_connector_solution_and_interpolation_convergence():
    errors=[]
    for s in (16,32,128):
        r=waveform_record(s=s);result=analyze_width(r,EWSettings(amplitude_source='manual',manual_amplitude=.37,min_accepted=2))
        deviations=[]
        for event in result.crossings:
            a,b=event['start_level_id'],event['end_level_id'];center=.57 if a==0 else .46
            def amplitude(u):
                q=u*(1-center)/(center*(1-u)+u*(1-center))
                h=.5*(1+np.tanh(10*(q-.5)/2)/np.tanh(10/4))
                return a+(b-a)*h
            exact=brentq(lambda u:amplitude(u)-.37,0,1)
            deviations.append(abs(event['source_crossing_ui']-(event['source_segment_start_ui']+exact)))
        assert {e['direction'] for e in result.crossings}=={'rising','falling'}
        assert result.rows[1]['left_accepted']==126 and result.rows[1]['right_accepted']==126
        errors.append(max(deviations))
    assert errors[-1]<errors[0]/10 and errors[-1]<1e-4


def test_no_eligible_events_missing_quality_and_point_mass():
    s=EWSettings(amplitude_source='manual',manual_amplitude=.5,min_accepted=2)
    result=analyze_width(waveform_record(constant=True),s)
    assert result.rows[1]['left_eligible']==0 and result.rows[1]['EW_full_ui'] is None
    r=waveform_record();result=analyze_width(r,replace(s,manual_amplitude=100))
    assert result.rows[1]['left_exclusion_rate']==1 and result.rows[1]['EW_full_ui'] is None
    counts=[dict(eligible=200,accepted=100,missing=100,ambiguous=0)]*2
    result=analyze_crossing_populations(np.linspace(.4,.6,100),np.linspace(1.4,1.6,100),s,run_id='quality',eye_id=0,amplitude=.5,period=1,counts=counts)
    assert result.rows[1]['status']=='conditional_incomplete' and result.rows[1]['tail_support_status']=='weak'
    result=analyze_crossing_populations(np.full(100,.5),np.full(100,1.5),s,run_id='mass',eye_id=0,amplitude=.5,period=1)
    assert result.rows[1]['EW_full_ui']==1
    assert result.rows[2]['EW_full_ui'] is None and 'point mass' in result.rows[2]['status']
    # The same policy is reached from an actual deterministic saved waveform.
    raw=r.snapshot.to_dict();raw.pop('lane_overrides')
    snapshot=ExperimentConfig.parse(raw);deterministic=replace(r,snapshot=snapshot,data=generate_experiment(snapshot))
    point=analyze_width(deterministic,s)
    assert point.rows[1]['EW_full_ui']==pytest.approx(1.,abs=1e-12)
    assert point.rows[2]['EW_full_ui'] is None and 'point mass' in point.rows[2]['status']
    final=r.data.waveform.final.copy();final[1:4]=[1.,0.,1.]
    changed=replace(r,data=replace(r.data,waveform=replace(r.data.waveform,final=final)))
    ringing=analyze_width(changed,s)
    assert ringing.rows[1]['left_ambiguous']>=1
    assert all(event['crossing_time_ui'] is None for event in ringing.crossings if event['acceptance_status']=='ambiguous')
    constant=replace(r,data=replace(r.data,waveform=replace(r.data.waveform,final=np.zeros_like(final))))
    plateau=analyze_width(constant,replace(s,manual_amplitude=0.))
    assert plateau.rows[1]['left_ambiguous']==126 and plateau.rows[1]['EW_full_ui'] is None


def test_eh_dependency_closed_diagnostic_and_no_fallback():
    r=waveform_record();eh=EHResult(EHSettings(),(dict(eye_id=0,estimate_type='fitted',closure_status='closed',y_center=.5),),(),())
    r=replace(r,eh_result=eh);blocked=analyze_width(r)
    assert blocked.rows[1]['EW_full_ui'] is None and 'EH closed' in blocked.rows[1]['status']
    result=analyze_width(r,EWSettings(diagnostic_closed_eh=True,min_accepted=2))
    assert result.rows[1]['EW_full_ui']>0 and result.rows[1]['EH_closure_status']=='closed' and result.rows[1]['amplitude_open_claim'] is False
    assert result.eh_dependency==eh_signature(eh)
    missing=analyze_width(r,EWSettings(eh_estimator='empirical'))
    assert 'no estimator substitution' in missing.rows[1]['status']


def test_fractional_saved_segment_and_render_invariance():
    r=waveform_record(s=15);w=r.data.waveform
    t,y=saved_segment(w,.63,1.41)
    np.testing.assert_allclose(y,np.interp(t*w.config.symbol_period,w.time,w.final),atol=1e-14)
    ew=analyze_width(r,EWSettings(amplitude_source='manual',manual_amplitude=.5,min_accepted=2));r=replace(r,ew_result=ew,ew_settings=ew.settings)
    before=w.final.copy();counts=None
    for mode in ('Raw Counts','Smooth Eye'):
        settings=replace(r.plot_settings,time_bins_per_ui=15,eye_rendering=mode,display_phase=.073,ew_overlay=True)
        arrays=render_run(Figure(),r,settings)
        if counts is None:counts=arrays['counts']
        else:np.testing.assert_array_equal(counts,arrays['counts'])
        assert r.ew_result is ew
    np.testing.assert_array_equal(before,w.final)


def test_selected_export_csv_json_workbook_consistency(tmp_path):
    from dual_tail_characterization.experiment_export import export_run
    from openpyxl import load_workbook
    r=waveform_record();eh=analyze_run(r);r=replace(r,eh_result=eh,eh_settings=eh.settings)
    ew=analyze_width(r,EWSettings(amplitude_source='manual',manual_amplitude=.5,min_accepted=2));r=replace(r,ew_result=ew,ew_settings=ew.settings,output_directory=str(tmp_path))
    export_run(r);saved=json.loads((tmp_path/'eye_width_analysis.json').read_text())
    assert saved['rows']==list(ew.rows) and len(saved['crossings'])==len(ew.crossings)
    rows=list(csv.DictReader((tmp_path/'eye_width.csv').open()))
    assert float(rows[1]['EW_full_ui'])==ew.rows[1]['EW_full_ui']
    book=load_workbook(tmp_path/'validation_results.xlsx',read_only=True)
    assert {'EW_Settings','EW_Crossings','EW_Event_Status','EW_Components','Eye_Width','EW_Validation','Eye_Height','EW_Analytical_Classes','EW_Boundary_Comparison','EW_Reference_Widths'}<=set(book.sheetnames)
    assert len(list(book['EW_Crossings'].values))==len(ew.crossings)+1;book.close()
    assert (tmp_path/'ew_eye_0_diagnostics.png').exists()


def test_controller_eh_invalidation_and_stale_event_rejection():
    c=RunController();r=waveform_record();ew=analyze_width(r,EWSettings(amplitude_source='manual',manual_amplitude=.5,min_accepted=2));r=replace(r,ew_result=ew)
    c.records[r.run_id]=r;c.selected_id=r.run_id
    c.set_eh_settings(r.run_id,EHSettings(alpha_lower=.02));assert c.records[r.run_id].ew_result is None
    changed=EHResult(EHSettings(),(dict(eye_id=0,estimate_type='fitted',closure_status='open',y_center=.6),),(),())
    c.records[r.run_id]=replace(c.records[r.run_id],eh_result=changed)
    c.accept((r.run_id,r.token,'eye_width',ew));assert c.records[r.run_id].ew_result is None
    c.close()


@pytest.mark.parametrize('kw',[{'alpha_left':0},{'reference_phase_ui':float('nan')},{'variance_floor_ui2':0},{'max_exclusion_rate':2},{'left_components':0},{'amplitude_source':'manual'},{'crossing_rule':'first'},{'min_accepted':1}])
def test_invalid_settings(kw):
    with pytest.raises(ValueError):EWSettings(**kw)
