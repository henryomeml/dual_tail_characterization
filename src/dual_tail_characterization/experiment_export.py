"""Selected-run export. Snapshot ownership is independent of current GUI inputs."""
from dataclasses import asdict, replace
import json
import hashlib
from pathlib import Path
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from .experiment_plotting import PLOT_LOCK, render_run
from .experiment_config import lane_preview
from .validation_workbook import RunTable, configuration_table, write_workbook
from .lane_benchmark import original_lane_records
from .lane_parameters import effective_parameters


def export_run(record):
    if record.data is None:
        raise ValueError("Run has no generated data")
    output=Path(record.output_directory)
    output.mkdir(parents=True,exist_ok=True)
    raw=record.snapshot.to_dict()
    tables=[t.export_table() for t in record.data.tables]
    from .eye_height import analyze_run, result_tables
    # Rendering never calculates EH. Export may calculate the explicitly saved
    # measurement settings once; independent ensembles need an explicit rule.
    eh=record.eh_result
    if eh is not None and record.eh_settings is not None and eh.settings!=record.eh_settings:
        eh=None  # Never export a cached estimate under different measurement settings.
    eh_status="unavailable: independent lanes require explicit phase and start/end conditioning"
    if eh is None and (record.eh_settings is not None or record.data.waveform is not None):
        eh=analyze_run(record,record.eh_settings)
        record=replace(record,eh_result=eh,eh_settings=eh.settings)
    if eh is not None:
        tables.extend(t.export_table() for t in result_tables(eh))
        eh_status="available; see individual estimate and validity statuses"
    from .eye_width import width_tables
    from .eye_width_plotting import current_width
    ew=current_width(record)
    tables.extend(t.export_table() for t in width_tables(ew,record.ew_settings))
    if ew is not None:
        from .ew_analytical import analytical_reference,analytical_tables
        reference=analytical_reference(record.snapshot,ew)
        tables.extend(t.export_table() for t in analytical_tables(reference))
        (output/'ew_analytical_reference.json').write_text(json.dumps(reference,indent=2,allow_nan=False),encoding='utf-8')
    from .shared_phase import shared_phase_tables
    from .shared_phase_plotting import current_shared_phase
    sp=current_shared_phase(record)
    tables.extend(t.export_table() for t in shared_phase_tables(sp,getattr(record,'shared_phase_settings',None)))
    from .eye_timing import current_eye_timing,timing_tables,waveform_signature
    timing=current_eye_timing(record)
    if timing and timing.waveform_signature!=waveform_signature(record):timing=None
    tables.extend(t.export_table() for t in timing_tables(timing))
    from .amplitude_metrics import current_amplitude_metrics,amplitude_tables
    amplitude=current_amplitude_metrics(record)
    if amplitude and amplitude.source_signature!=waveform_signature(record):amplitude=None
    tables.extend(t.export_table() for t in amplitude_tables(amplitude))
    from .eye_opening_overlay import overlay_geometry
    opening=overlay_geometry(record)
    if opening['status']=='available':
        tables.append(RunTable.from_records('dual_tail_eyes.csv','Dual_Tail_Overlay',opening['eyes'],kind='derived empirical drawing geometry; straight guides are not contours'))
        vertices=[dict(run_id=record.run_id,eye_id=row['eye_id'],kind=kind,**point) for row in opening['eyes'] for kind,points in [('diamond',row['vertices']),('full_width_marker',row['full_width_markers'])] for point in points]
        tables.append(RunTable.from_records('dual_tail_vertices.csv','Dual_Tail_Vertices',vertices,kind='unwrapped common UI coordinates'))
    from .eye_height_plotting import slice_coordinate
    display_projection=dict(view=record.plot_settings.view,display_offset_ui=record.plot_settings.display_phase,
        sampling_slice_displayed_ui=slice_coordinate(record,record.plot_settings),note="display projection only; never used to measure EH")
    tables.extend([
        RunTable.from_records("configured_levels.csv","Configured_Levels",raw["levels"],kind="prescribed"),
        RunTable.from_records("configured_lanes.csv","Configured_Lanes",effective_parameters(record.snapshot),kind="prescribed/derived; see mode"),
        RunTable.from_records("original_lane_benchmark.csv","Original_Benchmark",original_lane_records(),kind="original independent-lane benchmark; single sigma is not two endpoint sigmas"),
        configuration_table(dict(mode=raw["mode"],noise_model=raw["noise_model"],preset_name=raw["preset_name"],output_root=raw["output_root"])),
        RunTable.from_records("plot_settings.csv","Plot_Settings",[asdict(record.plot_settings)],kind="display only"),
        RunTable.from_records("run_record.csv","Run_Record",[dict(run_id=record.run_id,mode=raw["mode"],created_at=record.created_at,
            completed_at=record.completed_at,status=record.status,output_directory=str(output))],kind="run metadata")])
    # Avoid duplicate configuration.csv generated by the existing waveform exporter.
    tables[-3].source_csv="mode_settings.csv"
    tables[-3].sheet_name="Mode_Settings"
    if record.snapshot.mode=="history_endpoints":
        for name in ("incoming","outgoing","contexts"):
            tables.append(RunTable.from_records(f"{name}_prescribed.csv",f"{name.title()}_Prescribed",raw[name],kind="prescribed proposals / overrides"))
    arrays={name:array for name,array in record.data.arrays.items()}
    arrays["experiment_snapshot_json"]=np.asarray(record.snapshot.snapshot_json)
    with PLOT_LOCK:
        if record.data.waveform is not None:
            from .export import save_run
            extras={f"experiment_{k}":v for k,v in arrays.items()}
            save_run(record.data.waveform,output,description=record.data.summary,extra_tables=tables,numerical_arrays=extras)
        else:
            np.savez_compressed(output/"waveform.npz",**arrays,metadata_json=json.dumps(dict(mode="independent_lanes",waveform_available=False,
                explanation="independent finite 1UI lane realizations; no continuous waveform or constructed 2UI data")))
            config=configuration_table(raw["base"])
            tables=[config,*tables]
            for table in tables:
                table.write_csv(output)
            write_workbook(tables,output)
            (output/"config.json").write_text(record.snapshot.snapshot_json,encoding="utf-8")
            (output/"summary.json").write_text(json.dumps(dict(mode=record.snapshot.mode,summary=record.data.summary,waveform_status="unavailable",two_ui_status="unavailable"),indent=2),encoding="utf-8")
        # All snapshots and settings belong to this selected run, not the editor.
        (output/'run_data_tables.json').write_text(json.dumps([asdict(t) for t in record.data.tables],indent=2,allow_nan=False),encoding='utf-8')
        (output/"gui_config.json").write_text(record.snapshot.snapshot_json,encoding="utf-8")
        (output/"gui_plot_settings.json").write_text(json.dumps(asdict(record.plot_settings),indent=2),encoding="utf-8")
        views=[record.plot_settings.view]
        if record.data.waveform is None:
            views=list(dict.fromkeys([*views,"1UI pattern","Level histogram","Lane histogram"]))
        renderings={}
        def save_display(settings,filename):
            figure=Figure(figsize=(13,10) if settings.view=='Eye Width' else (9,5),dpi=150)
            FigureCanvasAgg(figure)
            histogram=render_run(figure,record,settings)
            metadata=dict(getattr(figure,"_eye_render_metadata",{}),run_id=record.run_id,
                snapshot_sha256=hashlib.sha256(record.snapshot.snapshot_json.encode()).hexdigest(),plot_settings=asdict(settings))
            figure.savefig(output/f"{filename}.png",metadata={"Description":json.dumps(metadata,sort_keys=True)})
            if histogram:
                if filename.endswith("_smooth"):
                    counts_file=filename.replace("_smooth","_raw_counts")+".npz"
                else:
                    counts_file=f"{filename}.npz" if filename.startswith("eye_") and filename.endswith("_raw_counts") else f"{filename}_raw_counts.npz"
                    np.savez_compressed(output/counts_file,**histogram)
                metadata["numerical_histogram_file"]=counts_file
            renderings[f"{filename}.png"]=metadata
            figure.clear()
        for index,view in enumerate(views):
            filename="selected_view" if index==0 else view.lower().replace(" ","_")
            save_display(replace(record.plot_settings,view=view),filename)
        # Keep existing waveform/raw exports above, and add explicitly separate
        # display products at the selected display phase and supersampling.
        for length in ((1,2) if record.data.waveform is not None else (1,)):
            view="1UI pattern" if length==1 else "2UI eye"
            save_display(replace(record.plot_settings,view=view,eye_rendering="Raw Counts"),f"eye_{length}ui_raw_counts")
            save_display(replace(record.plot_settings,view=view,eye_rendering="Smooth Eye"),f"eye_{length}ui_smooth")
        if ew is not None:
            for eye in sorted(set(r['eye_id'] for r in ew.rows)):
                save_display(replace(record.plot_settings,view='Eye Width',ew_eye=eye),f'ew_eye_{eye}_diagnostics')
        (output/'shared_phase_analysis.json').write_text(json.dumps(asdict(sp) if sp else dict(status='not computed or stale',settings=asdict(record.shared_phase_settings) if record.shared_phase_settings else None),indent=2,allow_nan=False),encoding='utf-8')
        (output/'amplitude_analysis.json').write_text(json.dumps(asdict(amplitude) if amplitude else dict(status='not computed or stale'),indent=2,allow_nan=False),encoding='utf-8')
        (output/'eye_timing_analysis.json').write_text(json.dumps(asdict(timing) if timing else dict(status='not computed or stale'),indent=2,allow_nan=False),encoding='utf-8')
        if timing or (output/'eye_timing_geometry.png').exists():
            save_display(replace(record.plot_settings,view='2UI eye'),'eye_timing_geometry')
            save_display(replace(record.plot_settings,view='Eye Center Offsets'),'eye_center_offsets')
        if sp is not None or (output/'shared_phase_diagnostics.png').exists():
            save_display(replace(record.plot_settings,view='Shared Phase'),'shared_phase_diagnostics')
        if record.plot_settings.view in ('Dual-tail eye-opening overlay','Dual-tail line schematic'):
            from .eye_opening_overlay import export_drawings
            export_drawings(record,output)
        (output/"rendering_summary.json").write_text(json.dumps(renderings,indent=2),encoding="utf-8")
        summary_path=output/"summary.json"
        summary=json.loads(summary_path.read_text(encoding="utf-8"))
        summary['shared_phase']=dict(status=sp.status,center_eye_id=sp.center_eye_id,final_min_eye_id=sp.final_min_eye_id,initial_phase_ui=sp.initial_phase_ui,final_phase_ui=sp.final_phase_ui,iteration_count=sp.iteration_count) if sp else dict(status='not computed or stale')
        summary['amplitude_metrics']=dict(status='computed_descriptive',shared_phase_ui=amplitude.metadata['shared_phase_ui'],task1_signature=amplitude.task1_signature,**{key:amplitude.metadata.get(key) for key in ('metric_source_signature','amplitude_quantity','vec_log_factor','vec_convention','vec_formula_version','vec_metadata_status','vec_metadata_reason')}) if amplitude else dict(status='not computed or stale')
        summary['eye_timing']=dict(status=timing.status,center_spread_ui=timing.center_spread_ui,center_spread_seconds=timing.center_spread_seconds,center_spread_ps=timing.center_spread_ps,task1_signature=timing.task1_signature) if timing else dict(status='not computed or stale')
        summary["eye_rendering"]=renderings
        summary["eye_height"]=dict(status=eh_status,settings=asdict(eh.settings) if eh else None,rows=list(eh.rows) if eh else [],display_projection=display_projection,EW="separate eye_width group",BER_SER="unavailable: no conversion")
        summary['eye_width']=dict(status='computed; see per-eye estimator/exclusion statuses' if ew else 'not computed or stale',settings=asdict(ew.settings) if ew else asdict(record.ew_settings) if record.ew_settings else None,rows=list(ew.rows) if ew else [],eh_dependency=ew.eh_dependency if ew else None)
        (output/'eye_width_analysis.json').write_text(json.dumps(dict(summary['eye_width'],crossings=list(ew.crossings) if ew else [],event_status=list(ew.event_status) if ew else [],components=list(ew.components) if ew else [],validation=list(ew.validation) if ew else []),indent=2,allow_nan=False),encoding='utf-8')
        (output/"eye_height_analysis.json").write_text(json.dumps(dict(status=eh_status,settings=asdict(eh.settings) if eh else None,rows=list(eh.rows) if eh else [],components=list(eh.components) if eh else [],populations=list(eh.populations) if eh else [],display_projection=display_projection),indent=2,allow_nan=False),encoding="utf-8")
        summary_path.write_text(json.dumps(summary,indent=2),encoding="utf-8")
    integrity_names=('waveform.npz','gui_config.json','gui_plot_settings.json','run_data_tables.json',
        'eye_height_analysis.json','eye_width_analysis.json','shared_phase_analysis.json',
        'eye_timing_analysis.json','amplitude_analysis.json')
    integrity={}
    for name in integrity_names:
        path=output/name
        if path.exists():
            with path.open('rb') as stream:integrity[name]=hashlib.file_digest(stream,'sha256').hexdigest()
    (output/'saved_run_integrity.json').write_text(json.dumps(dict(schema_version=1,sha256=integrity),indent=2),encoding='utf-8')
    return output
