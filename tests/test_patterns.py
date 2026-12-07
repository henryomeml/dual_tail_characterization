"""Reference-vector and integration tests; sources recorded in docs/test_patterns.md."""
from dataclasses import replace
import json
import tracemalloc
import numpy as np
import pytest
from dual_tail_characterization.test_patterns import CATALOG,generate_symbols,normalize_pattern
from dual_tail_characterization.experiment_config import ExperimentConfig,clear_preset
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.lane_parameters import LaneDraft
from dual_tail_characterization.eyes import paired_eyes

# Independent published vectors: IEEE final comment #72 and Palkert/Gupta slide 5.
V13='1031320220111130103121231210012102121023131112'
V31='22222222222222012222222222220002222222222201201222'

@pytest.mark.parametrize('name,expected',[('PRBS13Q',V13),('PRBS31Q',V31),('JP03A','03'*12),('JP03B','03030303030303030303030303030330303030303030303030303030303030')])
def test_published_vectors(name,expected):
    actual=generate_symbols({'name':name},4,len(expected))
    assert ''.join(map(str,actual.symbols))==expected
    assert not actual.symbols.flags.writeable

@pytest.mark.parametrize('name',['PRBS13Q','PRBS31Q','JP03A','JP03B','linearity','square'])
def test_named_reproduction_and_offsets(name):
    whole=generate_symbols({'name':name},4,300)
    part=generate_symbols({'name':name,'offset_symbols':117},4,50)
    np.testing.assert_array_equal(part.symbols,whole.symbols[117:167])
    assert part.before[-1]==whole.symbols[116]
    assert part.after[0]==whole.symbols[167]
    assert whole.metadata['retained_sha256']==generate_symbols({'name':name},4,300).metadata['retained_sha256']

@pytest.mark.parametrize('name,period',[('PRBS13Q',8191),('PRBS31Q',2**31-1),('JP03B',62)])
def test_real_period_boundary_and_partial_end(name,period):
    start=generate_symbols({'name':name},4,20)
    crossing=generate_symbols({'name':name,'offset_symbols':period-3},4,9)
    np.testing.assert_array_equal(crossing.symbols[3:],start.symbols[:6])
    assert crossing.after[0]==start.symbols[6]
    partial=generate_symbols({'name':name},4,4)
    assert partial.after[0]==start.symbols[4]
    assert partial.metadata['capture_kind']=='partial_capture'


def test_prbs31_short_run_is_bounded_memory_at_arbitrary_offset():
    tracemalloc.start()
    result=generate_symbols({'name':'PRBS31Q','offset_symbols':2**50+123},4,128)
    _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    assert len(result.symbols)==128 and peak<2_000_000
    assert result.metadata['period_symbols']==2**31-1
    assert result.metadata['capture_kind']=='partial_capture'


def test_fixed_profiles_are_explicit():
    linearity=generate_symbols({'name':'linearity'},4,160)
    np.testing.assert_array_equal(linearity.symbols,np.repeat([0,1,2,3,0,3,0,3,2,1],16))
    square=generate_symbols({'name':'square'},4,16)
    np.testing.assert_array_equal(square.symbols,[3]*8+[0]*8)
    assert 'legacy' in linearity.metadata['profile']
    assert square.metadata['capture_kind']=='one_full_period'
    assert generate_symbols({'name':'square'},4,32).metadata['capture_kind']=='repeated_full_periods'
    assert generate_symbols({'name':'square'},4,33).metadata['capture_kind']=='full_periods_plus_partial'


def test_custom_order_dwell_and_finite_explicit_guards():
    result=generate_symbols({'name':'custom_square','low_level':1,'high_level':4,'low_dwell_ui':2,'high_dwell_ui':3},5,8)
    np.testing.assert_array_equal(result.symbols,[4,4,4,1,1,4,4,4])
    result=generate_symbols({'name':'custom_linearity','level_order':[2,0,1],'dwell_ui':[1,2,1]},3,6)
    np.testing.assert_array_equal(result.symbols,[2,0,0,1,2,0])
    source=dict(name='explicit',sequence=[0,1,2,3,1,2],offset_symbols=1)
    result=generate_symbols(source,4,3)
    np.testing.assert_array_equal(result.symbols,[1,2,3])
    assert result.before[-1]==0 and result.after[0]==1
    repeat=generate_symbols(dict(source,repeat=True,offset_symbols=5),4,4)
    np.testing.assert_array_equal(repeat.symbols,[2,0,1,2])
    assert repeat.before[-1]==1
    with pytest.raises(ValueError,match='shorter'):generate_symbols(source,4,6)

@pytest.mark.parametrize('settings,n',[
    ({'name':'SSPRQ'},4),({'name':'PRBS13Q'},2),({'name':'PRBS31Q','initial_state':'0'*31},4),
    ({'name':'custom_square','low_level':1,'high_level':1},2),({'name':'custom_square','high_dwell_ui':1.5},2),
    ({'name':'custom_linearity','level_order':[0,4],'dwell_ui':[1,1]},4),({'name':'custom_linearity','dwell_ui':[0]},4),
    ({'name':'random','offset_symbols':1},2),({'name':'JP03A','offset_symbols':-1},4),({'name':'explicit','sequence':[0,4]},4)])
def test_invalid_and_unavailable(settings,n):
    with pytest.raises(ValueError):generate_symbols(settings,n,10)


def configured(mode='shared_endpoints',n=4,name='JP03B',count=100,offset=0):
    raw=clear_preset(mode,n).to_dict();raw['base'].update(n_symbols=count,samples_per_ui=32)
    raw['pattern']=dict(name=name,offset_symbols=offset)
    return ExperimentConfig.parse(raw)

@pytest.mark.parametrize('mode',['shared_endpoints','history_endpoints','continuous_filter'])
def test_pipeline_lane_preservation_counts_and_contexts(mode):
    snapshot=configured(mode,count=37,offset=28)
    draft=LaneDraft(snapshot) if mode!='continuous_filter' else None
    if draft:
        draft.rows[3].update(kappa=12,phase_shift=.03)
        snapshot=draft.apply()
    before=snapshot.snapshot_json
    data=generate_experiment(snapshot)
    expected=generate_symbols(snapshot.to_dict()['pattern'],4,37)
    np.testing.assert_array_equal(data.waveform.symbol_indices,expected.symbols)
    assert snapshot.snapshot_json==before
    tables={t.source_csv:t for t in data.tables}
    transition=tables['pattern_transition_counts.csv']
    rows=[dict(zip(transition.columns,row)) for row in transition.rows]
    assert sum(row['count'] for row in rows)==36
    assert any(row['status']=='unobserved' for row in rows)
    if mode=='history_endpoints':
        validation=tables['lane_validation.csv']
        missing=[dict(zip(validation.columns,row)) for row in validation.rows if 'unobserved lane' in str(row)]
        assert missing
    if mode!='continuous_filter':
        np.testing.assert_array_equal(data.waveform.final[::32],data.waveform.symbol_endpoint_values)
        one,two=paired_eyes(data.waveform)
        np.testing.assert_array_equal(one.traces,two.traces[:,:33])
    if mode=='history_endpoints':
        assert data.arrays['contexts'][0,0]==expected.before[-1]
        assert data.arrays['contexts'][-1,-1]==expected.after[0]
        assert expected.after[0]!=expected.symbols[0] # no partial-record wrap
    if mode=='continuous_filter':
        guard_count=data.waveform.metadata['guard_symbols_per_side']
        neighbors=generate_symbols(snapshot.to_dict()['pattern'],4,37,guard_count=guard_count)
        np.testing.assert_array_equal(data.waveform.guard_symbol_indices[:guard_count],neighbors.before)
        np.testing.assert_array_equal(data.waveform.guard_symbol_indices[-guard_count:],neighbors.after)


def test_same_lanes_different_patterns_and_pam2():
    a=configured(name='JP03A');raw=a.to_dict();raw['pattern']['name']='PRBS13Q';b=ExperimentConfig.parse(raw)
    for key in ('levels','lanes','base','incoming','outgoing','contexts'):assert a.to_dict()[key]==b.to_dict()[key]
    c=configured(n=2,name='custom_square')
    data=generate_experiment(c)
    assert set(data.waveform.symbol_indices)=={0,1}
    raw=clear_preset('independent_lanes').to_dict();raw['pattern']={'name':'JP03A'}
    with pytest.raises(ValueError,match='ordered test pattern'):ExperimentConfig.parse(raw)


def test_export_selected_pattern_snapshot(tmp_path):
    import csv
    from openpyxl import load_workbook
    from dual_tail_characterization.experiment_export import export_run
    from dual_tail_characterization.run_controller import RunRecord,now
    from dual_tail_characterization.experiment_plotting import PlotSettings
    snapshot=configured('history_endpoints',count=66,offset=59)
    data=generate_experiment(snapshot)
    record=RunRecord('pattern','token',snapshot,PlotSettings(time_bins_per_ui=16),str(tmp_path),'complete',now(),now(),data)
    export_run(record)
    assert ExperimentConfig.parse(json.loads((tmp_path/'gui_config.json').read_text()))==snapshot
    with open(tmp_path/'pattern_transition_counts.csv',newline='') as f:rows=list(csv.DictReader(f))
    assert sum(int(row['count']) for row in rows)==65
    book=load_workbook(tmp_path/'validation_results.xlsx',data_only=True)
    for sheet in ('Pattern_Metadata','Pattern_Symbols','Pattern_Level_Counts','Pattern_Transition_Matrix','Effective_Lane_Parameters'):assert sheet in book.sheetnames
    assert book['Pattern_Symbols'].max_row==67
    book.close()
    with np.load(tmp_path/'waveform.npz') as values:
        np.testing.assert_array_equal(values['experiment_pattern_symbols'],data.waveform.symbol_indices)


def test_select_pattern_on_existing_custom_history_snapshot():
    from dual_tail_characterization.test_patterns import with_pattern
    source=clear_preset('history_endpoints')
    draft=LaneDraft(source);draft.rows[3].update(kappa=12,phase_shift=.04)
    source=draft.apply()
    selected=with_pattern(source,{'name':'JP03B'})
    for key in ('levels','lanes','incoming','outgoing','contexts'):
        assert source.to_dict()[key]==selected.to_dict()[key]
    assert selected.to_dict()['lane_overrides'][3]['kappa']==12
    assert selected.to_dict()['lane_overrides'][3]['phase_shift']==.04
    assert 'pattern' not in source.to_dict()
