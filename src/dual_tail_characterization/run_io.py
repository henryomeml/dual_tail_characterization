"""Restore exported numerical runs without regeneration or remeasurement."""
import json
import hashlib
from dataclasses import fields,replace
from pathlib import Path
from types import MappingProxyType
import numpy as np
from .config import Config
from .waveform import Waveform
from .experiment_config import ExperimentConfig
from .experiment_backend import RunData,TableData
from .experiment_plotting import PlotSettings
from .run_controller import RunRecord,now
from .eye_height import EHResult,EHSettings
from .eye_width import EWResult,EWSettings
from .shared_phase import SharedPhaseResult,SharedPhaseSettings
from .eye_timing import EyeTimingResult,waveform_signature,phase_signature
from .amplitude_metrics import AmplitudeResult


def load_saved_run(directory,*,output_directory=None):
    """Read exact saved samples/caches; preserve historical metric versions as such.

    Subsequent exports default to a different directory to protect the source.
    """
    source=Path(directory).resolve()
    def read(name):
        path=source/name
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    integrity=read('saved_run_integrity.json')
    for name,expected in integrity.get('sha256',{}).items():
        if Path(name).name!=name:raise ValueError('Invalid saved-run integrity filename')
        with (source/name).open('rb') as stream:actual=hashlib.file_digest(stream,'sha256').hexdigest()
        if actual!=expected:raise ValueError('Saved-run integrity mismatch: '+name)
    snapshot=ExperimentConfig.parse(read('gui_config.json'))
    plot=read('gui_plot_settings.json')
    if not plot:plot=read('dual_tail_drawing_settings.json').get('plot_settings',{})
    with np.load(source/'waveform.npz',allow_pickle=False) as saved:
        embedded_names=('experiment_snapshot_json','experiment_experiment_snapshot_json')
        for name in embedded_names:
            if name in saved:
                embedded=ExperimentConfig.parse(json.loads(str(saved[name])))
                if embedded!=snapshot:raise ValueError('Saved configuration differs from embedded waveform snapshot')
        arrays={k.removeprefix('experiment_'):saved[k].copy() for k in saved.files if k.startswith('experiment_') and k not in embedded_names}
        if 'config_json' in saved:
            config=Config(**json.loads(str(saved['config_json'])))
            if config!=snapshot.config:raise ValueError('Saved waveform configuration mismatch')
            values={f.name:saved[f.name].copy() for f in fields(Waveform) if f.name in saved}
            values.update(config=config,metadata=json.loads(str(saved['metadata_json'])),valid_interval=tuple(saved['valid_interval']))
            waveform=Waveform(**values)
        else:
            if snapshot.mode!='independent_lanes':raise ValueError('Continuous run has no saved waveform configuration')
            waveform=None
            arrays.update({k:saved[k].copy() for k in saved.files if k!='metadata_json' and not k.startswith('experiment_')})
    for value in [*arrays.values(),*(vars(waveform).values() if waveform is not None else [])]:
        if isinstance(value,np.ndarray):value.flags.writeable=False
    tables=[]
    for row in read('run_data_tables.json') or []:
        row=dict(row,columns=tuple(row['columns']),rows=tuple(tuple(r) for r in row['rows']),units=tuple(tuple(r) for r in row.get('units',[])))
        tables.append(TableData(**row))
    sp=read('shared_phase_analysis.json');timing=read('eye_timing_analysis.json');amplitude=read('amplitude_analysis.json')
    run_id=sp.get('run_id') or timing.get('run_id') or amplitude.get('run_id') or source.name
    record=RunRecord(run_id,'loaded-'+source.name,snapshot,PlotSettings(**plot),str(output_directory or source.with_name(source.name+'_reloaded')),'complete',now(),data=RunData(snapshot.mode,waveform,MappingProxyType(arrays),tuple(tables),f'Restored exact numerical samples from {source}; no generation or fitting'))
    eh=read('eye_height_analysis.json')
    if eh.get('settings') and eh.get('rows'):
        result=EHResult(EHSettings(**eh['settings']),tuple(eh['rows']),tuple(eh.get('components',[])),tuple(eh.get('populations',[])))
        record=replace(record,eh_result=result,eh_settings=result.settings)
    ew=read('eye_width_analysis.json')
    if ew.get('settings') and ew.get('rows'):
        values={f.name:ew[f.name] for f in fields(EWResult) if f.name in ew}
        values['settings']=EWSettings(**ew['settings'])
        for name in ('rows','crossings','event_status','components','validation'):
            if name in values:values[name]=tuple(values[name])
        values['crossings']=tuple(dict(event,**({'candidate_crossings_source_ui':tuple(event['candidate_crossings_source_ui'])} if 'candidate_crossings_source_ui' in event else {})) for event in values.get('crossings',()))
        result=EWResult(**values);record=replace(record,ew_result=result,ew_settings=result.settings)
    if 'source_signature' in sp:
        sp=dict(sp,settings=SharedPhaseSettings(**sp['settings']))
        for name in ('iterations','eyes','minimum_eye_changes'):sp[name]=tuple(sp[name])
        result=SharedPhaseResult(**sp)
        if waveform is None or result.source_signature!=waveform_signature(record):raise ValueError('Shared-phase waveform signature mismatch')
        record=replace(record,shared_phase_result=result,shared_phase_settings=result.settings)
    if 'task1_signature' in timing:
        if timing['task1_signature']!=phase_signature(record.shared_phase_result) or timing['waveform_signature']!=waveform_signature(record):raise ValueError('Timing source signature mismatch')
        timing=dict(timing,rows=tuple(timing['rows']),skew=tuple(timing['skew']))
        record=replace(record,eye_timing_result=EyeTimingResult(**timing))
    if 'task1_signature' in amplitude:
        if amplitude['task1_signature']!=phase_signature(record.shared_phase_result) or amplitude['source_signature']!=waveform_signature(record):raise ValueError('Amplitude source signature mismatch')
        amplitude=dict(amplitude,eyes=tuple(amplitude['eyes']),levels=tuple(amplitude['levels']))
        record=replace(record,amplitude_result=AmplitudeResult(**amplitude))
    return record
