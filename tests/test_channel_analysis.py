from dataclasses import replace, asdict
from types import SimpleNamespace
import csv
import json
import numpy as np
import pytest
from dual_tail_characterization.numerical_channels import Capture, ChannelStore, STRUCTURES
from dual_tail_characterization.channel_analysis import (ChannelSettings, ImportedAdapter, analyze_capture,
                                                         AnalysisSession, signature, metadata)
from dual_tail_characterization.channel_comparison import comparison_rows, export_comparison
from dual_tail_characterization.experiment_config import preset
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.eye_height import analyze_run, analyze_populations
from dual_tail_characterization.eye_width import analyze_width, analyze_crossing_populations


@pytest.fixture(scope='module')
def known():
    raw=preset().to_dict()
    raw['base'].update(n_symbols=512,samples_per_ui=32)
    for level in raw['levels']:
        level['sigma']=.02  # Known fixture with unambiguous receiver decisions.
    from dual_tail_characterization.experiment_config import ExperimentConfig
    snapshot=ExperimentConfig.parse(raw)
    data=generate_experiment(snapshot)
    w=data.waveform
    capture=Capture('Known PAM4','',None,'known_reference.csv',('time','amplitude'),'V','s',
        STRUCTURES[0],'Acquisition time base',w.config.symbol_period,4,0.,w.time,w.final,
        ((0,len(w.time)),),(0.,))
    record=SimpleNamespace(run_id='direct',data=data,snapshot=snapshot,eh_result=None)
    settings=ChannelSettings(alpha_lower=.1,alpha_upper=.1,alpha_left=.1,alpha_right=.1,
                             min_tail_observations=1.,min_accepted=2,max_exclusion_rate=1.)
    return capture,record,settings


def test_direct_accepted_pipeline_equivalence(known):
    capture,record,s=known
    adapter=ImportedAdapter(capture,s)
    np.testing.assert_array_equal([r['label'] for r in adapter.records],record.data.waveform.symbol_indices)
    direct=analyze_run(record,s.eh(.5));adapted=analyze_run(adapter.record,s.eh(.5))
    for a,b in zip(direct.rows,adapted.rows):
        if a['estimate_type'] in ('empirical','fitted'):
            assert a['EH']==pytest.approx(b['EH'],abs=1e-12)
    for eye in range(3):
        setting=s.ew(eye,eye+.5)
        expected=analyze_width(record,setting)
        actual=analyze_width(adapter.record,setting)
        for kind in ('empirical','fitted'):
            a=next(r for r in expected.rows if r['estimate_type']==kind)
            b=next(r for r in actual.rows if r['estimate_type']==kind)
            assert a['ell_ui']==pytest.approx(b['ell_ui'],abs=1e-12)
            assert a['r_ui']==pytest.approx(b['r_ui'],abs=1e-12)


def test_continuous_sequence_and_raw_unchanged(known):
    c,_,s=known
    before=c.amplitude.copy()
    result=analyze_capture(c,s)
    assert result['shared_phase']['status']=='converged'
    assert result['eye_timing'] is not None
    assert sum(r['metric']=='EH_shared' and r['status']=='valid' for r in result['metrics'])==3
    np.testing.assert_array_equal(before,c.amplitude)


@pytest.mark.parametrize('width',[1,2])
def test_segmented_no_artificial_crossings(known,width):
    c,_,s=known
    # Constant segments deliberately alternate levels; joins must never become events.
    n=80;local=np.arange(width*16+1)/16
    t=np.tile(local,n)*c.symbol_period_s
    v=np.concatenate([np.full(len(local),float(i%4)) for i in range(n)])
    spans=tuple((i*len(local),(i+1)*len(local)) for i in range(n))
    capture=replace(c,time=t,amplitude=v,structure=STRUCTURES[width],time_basis='Local to each segment',segments=spans)
    adapter=ImportedAdapter(capture,s)
    assert all(a['segment_id']==b['segment_id'] for a,b in adapter.transitions)
    result=analyze_capture(capture,s)
    assert any(r['metric']=='EH_initial_slice' and r['status']=='valid' for r in result['metrics'])
    assert all(r['value'] is None for r in result['metrics'] if r['metric']=='EW')


def test_failure_isolation_and_invalidation(known):
    c,_,s=known;store=ChannelStore();session=AnalysisSession(store)
    store.replace('A',c);store.replace('B',replace(c,pam_order=2))
    session.configure('A',s);session.configure('B',s)
    session.analyze('B');session.analyze('A')
    assert session.current('B')['status']=='failed'
    assert session.current('A')['status']=='complete'
    a=session.current('A')
    session.configure('B',replace(s,levels=(0.,1.)))
    assert session.current('B') is None and session.current('A') is a
    store.replace('A',replace(c,name='changed'));session.invalidate('A')
    assert session.current('A') is None


def test_fit_failure_preserves_empirical(known,monkeypatch):
    c,_,s=known
    def fail(*args):raise RuntimeError('controlled fit failure')
    monkeypatch.setattr('dual_tail_characterization.eye_height.fit_gaussian_mixture',fail)
    result=analyze_capture(c,replace(s,method='both'))
    assert any(r['metric'].startswith('EH') and r['method']=='empirical' and r['value'] is not None for r in result['metrics'])
    assert all(r['value'] is None for r in result['metrics'] if r['metric'].startswith('EH') and r['method']=='fitted')


def synthetic_result(c,s,value):
    return dict(signature=signature(c,s),status='complete',metadata=metadata(c),settings=asdict(s),
        metrics=[dict(eye_id=0,metric='EH_shared',method='empirical',unit=c.amplitude_unit,
                      value=value,status='valid',reason='')])


def test_comparison_units_direction_and_stale_export(known,tmp_path):
    c,_,s=known;store=ChannelStore();session=AnalysisSession(store)
    b=replace(c,name='B',amplitude_unit='mV',amplitude=c.amplitude*1000)
    store.replace('A',c);store.replace('B',b)
    session.configure('A',s);session.configure('B',replace(s,levels=tuple(x*1000 for x in s.levels)))
    session.results['A']=synthetic_result(c,s,1.)
    session.results['B']=synthetic_result(b,session.settings['B'],1100.)
    row=comparison_rows(session)[0]
    assert row['difference_B_minus_A']==pytest.approx(.1)
    session.configure('B',replace(session.settings['B'],alpha_lower=.02))
    output=export_comparison(session,tmp_path)
    document=json.loads((output/'comparison.json').read_text())
    assert document['channels']['B']['result'] is None
    assert document['comparison'][0]['B_value'] is None
    with (output/'comparison.csv').open(encoding='utf-8-sig') as f:
        assert next(csv.DictReader(f))['difference_B_minus_A']==''
    assert (output/'channel_comparison.xlsx').exists()
    sa=replace(s,method='fitted')
    sb=replace(s,method='fitted',levels=(0,1000,2000,3000),amplitude_variance_floor=.01)
    for key,capture,settings,value in [('A',c,sa,1.),('B',b,sb,1100.)]:
        session.configure(key,settings)
        session.results[key]=synthetic_result(capture,settings,value)
        session.results[key]['metrics'][0]['method']='fitted'
    assert comparison_rows(session)[0]['difference_B_minus_A']==pytest.approx(.1)
    session.configure('B',replace(sb,amplitude_variance_floor=.02))
    session.results['B']=synthetic_result(b,session.settings['B'],1100.)
    session.results['B']['metrics'][0]['method']='fitted'
    assert comparison_rows(session)[0]['difference_B_minus_A'] is None


def test_incompatible_probabilities_and_pam_order(known):
    c,_,s=known;store=ChannelStore();session=AnalysisSession(store)
    for key in ('A','B'):
        store.replace(key,c);session.configure(key,s)
        session.results[key]=synthetic_result(c,s,1.)
    session.configure('B',replace(s,alpha_left=.02))
    session.results['B']=synthetic_result(c,session.settings['B'],1.1)
    assert comparison_rows(session)[0]['difference_B_minus_A'] is None
    b=replace(c,pam_order=2);store.replace('B',b)
    session.results['B']=synthetic_result(b,session.settings['B'],1.1)
    assert 'PAM' in comparison_rows(session)[0]['difference_reason']


def test_unknown_sync_never_infers_delay_and_incompatible_units(known):
    c,_,s=known;store=ChannelStore();session=AnalysisSession(store)
    for key in ('A','B'):
        store.replace(key,c);session.configure(key,s)
        session.results[key]=synthetic_result(c,s,1.)
        session.results[key]['metrics'][0].update(metric='shared_phase',unit='UI')
    assert comparison_rows(session)[0]['difference_B_minus_A'] is None
    store.relationship='Simultaneous capture with a shared time reference'
    assert comparison_rows(session)[0]['difference_B_minus_A'] is None
    b=replace(c,amplitude_unit='W');store.replace('B',b)
    session.results['A']=synthetic_result(c,s,1.)
    session.results['B']=synthetic_result(b,s,1.)
    assert all('units' in r['difference_reason'] for r in comparison_rows(session))


def test_insufficient_levels_and_sparse_slices(known):
    c,_,s=known
    result=analyze_capture(replace(c,amplitude=np.zeros(len(c.amplitude))),s)
    assert all(r['value'] is None for r in result['metrics'] if r['metric'].startswith('EH'))
    # Sparse record interpolation cannot supply unsupported slices or invented transitions.
    sparse=replace(c,time=np.array([0.,4.])*c.symbol_period_s,amplitude=np.array([0.,3.]),segments=((0,2),))
    result=analyze_capture(sparse,s)
    assert result['slice_support']['accepted']==0
    assert all(r['value'] is None for r in result['metrics'] if r['metric']=='EW')
    ambiguous=replace(c,amplitude=np.full(len(c.amplitude),1.5))
    result=analyze_capture(ambiguous,s)
    assert result['slice_support']['unsupported_nominal_labels']>0
    assert all(r['value'] is None for r in result['metrics'] if r['metric'].startswith('EH'))


def test_two_ui_true_transitions_use_only_segment_crossings(known):
    c,_,s=known
    t=np.arange(65)/32
    rows=[];amps=[];spans=[]
    for i in range(120):
        a,b=i%4,(i//4)%4
        # Two explicit supported plateau centers, with one linear transition between.
        amps.extend(np.interp(t,[0.,.5,1.5,2.],[a,a,b,b]))
        rows.extend(t*c.symbol_period_s);spans.append((i*65,(i+1)*65))
    capture=replace(c,time=np.array(rows),amplitude=np.array(amps),structure=STRUCTURES[2],
                    time_basis='Local to each segment',segments=tuple(spans))
    adapter=ImportedAdapter(capture,s)
    result=adapter.width(adapter.record,s.ew(0,.5))
    assert result.rows[1]['left_accepted']>0
    assert result.rows[1]['right_accepted']>0
    for side in ('left','right'):
        times=[e['crossing_time_ui'] for e in result.crossings if e['side']==side and e['acceptance_status']=='accepted']
        assert len(times)==result.rows[1][side+'_accepted']
    samples,ids=adapter.populations(.5)
    direct=analyze_populations(samples,[None]*4,s.eh(.5),run_id=adapter.record.run_id,unit='V')
    assert adapter.amplitude(adapter.record,s.eh(.5)).rows[1]['EH']==direct.rows[1]['EH']
