import json
from dataclasses import asdict,fields,replace
import numpy as np
import pytest
from test_eye_timing import record
from dual_tail_characterization.eye_timing import compute_eye_timing
from dual_tail_characterization.amplitude_metrics import compute_amplitude_metrics
from dual_tail_characterization.run_io import load_saved_run
from dual_tail_characterization.waveform import Waveform


def persist(record,path):
    path.mkdir()
    w=record.data.waveform
    arrays={f.name:getattr(w,f.name) for f in fields(Waveform) if isinstance(getattr(w,f.name),np.ndarray)}
    arrays.update(config_json=json.dumps(w.config.to_dict()),metadata_json=json.dumps(w.metadata),valid_interval=np.asarray(w.valid_interval),experiment_experiment_snapshot_json=record.snapshot.snapshot_json)
    np.savez_compressed(path/'waveform.npz',**arrays)
    (path/'run_data_tables.json').write_text(json.dumps([asdict(t) for t in record.data.tables]))
    (path/'gui_config.json').write_text(record.snapshot.snapshot_json)
    (path/'gui_plot_settings.json').write_text(json.dumps(asdict(record.plot_settings)))
    for file,result in [('shared_phase_analysis.json',record.shared_phase_result),('eye_timing_analysis.json',record.eye_timing_result),('amplitude_analysis.json',record.amplitude_result),('eye_width_analysis.json',record.ew_result)]:
        if result:(path/file).write_text(json.dumps(asdict(result)))


def test_exact_saved_samples_results_and_separate_output(record,tmp_path):
    r=replace(record,eye_timing_result=compute_eye_timing(record),amplitude_result=compute_amplitude_metrics(record))
    path=tmp_path/'saved';persist(r,path);loaded=load_saved_run(path)
    assert loaded.data.tables==r.data.tables
    assert loaded.snapshot==r.snapshot and loaded.plot_settings==r.plot_settings
    assert loaded.shared_phase_result==r.shared_phase_result
    assert loaded.eye_timing_result==r.eye_timing_result and loaded.amplitude_result==r.amplitude_result
    for f in fields(Waveform):
        a=getattr(r.data.waveform,f.name);b=getattr(loaded.data.waveform,f.name)
        if isinstance(a,np.ndarray):np.testing.assert_array_equal(a,b);assert not b.flags.writeable
    assert loaded.output_directory!=str(path.resolve())


def test_reject_configuration_tampering(record,tmp_path):
    path=tmp_path/'saved';persist(record,path)
    raw=json.loads((path/'gui_config.json').read_text());raw['base']['seed']+=1
    (path/'run_data_tables.json').write_text(json.dumps([asdict(t) for t in record.data.tables]))
    (path/'gui_config.json').write_text(json.dumps(raw))
    with pytest.raises(ValueError,match='snapshot'):load_saved_run(path)


def test_reject_stale_cache_binding(record,tmp_path):
    path=tmp_path/'saved';persist(record,path)
    raw=json.loads((path/'shared_phase_analysis.json').read_text());raw['source_signature']='invalid'
    (path/'shared_phase_analysis.json').write_text(json.dumps(raw))
    with pytest.raises(ValueError,match='signature'):load_saved_run(path)


def test_reject_integrity_mismatch(record,tmp_path):
    path=tmp_path/'saved';persist(record,path)
    (path/'saved_run_integrity.json').write_text(json.dumps({'schema_version':1,'sha256':{'waveform.npz':'wrong'}}))
    with pytest.raises(ValueError,match='integrity mismatch'):load_saved_run(path)


def test_crossing_candidates_restore_tuple_schema(record,tmp_path):
    from dual_tail_characterization.eye_width import EWResult,EWSettings
    settings=EWSettings(amplitude_source='manual',manual_amplitude=.5)
    ew=EWResult(settings,({'eye_id':0,'ell_ui':.75,'r_ui':1.25,'EW_full_ui':.5},),crossings=({'candidate_crossings_source_ui':(.75,),'acceptance_status':'accepted'},))
    record=replace(record,ew_result=ew,ew_settings=settings)
    path=tmp_path/'saved';persist(record,path)
    loaded=load_saved_run(path)
    assert asdict(loaded.ew_result)==asdict(ew)
    assert isinstance(loaded.ew_result.crossings[0]['candidate_crossings_source_ui'],tuple)
