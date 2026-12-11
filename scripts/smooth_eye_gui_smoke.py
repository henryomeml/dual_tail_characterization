"""Verify automatic eye-mode redraw and immutable selected-run exports in Tk."""
import hashlib
import json
from pathlib import Path
import time
import tkinter as tk
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.experiment_config import ExperimentConfig,clear_preset

out=Path('runs/smooth_eye_gui');out.mkdir(parents=True,exist_ok=True)
try:root=tk.Tk()
except tk.TclError as exc:
    (out/'smoke_report.json').write_text(json.dumps(dict(status='unavailable',reason=str(exc))))
    raise SystemExit(0)
app=PamApplication(root);errors=[];root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
def pump(duration=.5):
    until=time.monotonic()+duration
    while time.monotonic()<until:root.update();time.sleep(.02)
def wait():
    until=time.monotonic()+180
    while app.controller.busy and time.monotonic()<until:pump(.1)
    pump(.1);assert not app.controller.busy
raw=clear_preset(n=2).to_dict();raw['base'].update(n_symbols=128,samples_per_ui=32);raw['output_root']=str(out)
app.load_snapshot(ExperimentConfig.parse(raw));app.plot_vars['time_bins_per_ui'].set('16');app.plot_vars['max_traces'].set('20')
app.plot_vars['eye_rendering'].set('Smooth Eye');app.plot_vars['view'].set('2UI eye');app.generate();wait()
run_id=app.controller.selected_id;record=app.controller.records[run_id];assert record.data is not None
source_hash=hashlib.sha256(record.data.waveform.final.tobytes()).hexdigest();tables=record.data.tables
count_entries=list(app.figure._eye_hist_cache.values());counts=count_entries[-1][1]
assert app.figure._eye_render_metadata['eye_rendering']=='Smooth Eye'
subset=app.figure._eye_render_metadata['display_row_ids']
app.controller.start=lambda *a,**k:(_ for _ in ()).throw(AssertionError('Display setting regenerated waveform'))
app.plot_vars['eye_rendering'].set('Raw Counts');pump()
assert app.figure._eye_render_metadata['eye_rendering']=='Raw Counts'
assert any(entry[1] is counts for entry in app.figure._eye_hist_cache.values())
app.plot_vars['eye_rendering'].set('Smooth Eye');app.plot_vars['supersampling'].set('4');pump(1)
assert app.figure._eye_render_metadata['supersampling']==4
assert app.figure._eye_render_metadata['display_row_ids']==subset
record=app.controller.records[run_id]
assert len(app.controller.records)==1 and record.data.tables is tables
assert hashlib.sha256(record.data.waveform.final.tobytes()).hexdigest()==source_hash
app.edit_tables['levels'].rows[0]['sigma']=.3;app._inputs_changed();pump(.3)
app.export_selected();wait()
summary=json.loads((Path(record.output_directory)/'rendering_summary.json').read_text())
assert summary['eye_2ui_smooth.png']['supersampling']==4
assert summary['eye_2ui_smooth.png']['displayed_traces']==20
saved=json.loads((Path(record.output_directory)/'gui_config.json').read_text())
assert saved['levels'][0]['sigma']==.02
assert not errors
report=dict(status='pass',checks=['automatic Raw Counts/Smooth Eye/4x redraw','no regeneration or new run','raw histogram cache retained','same deterministic display subset','waveform and analysis tables unchanged','selected snapshot and 4x rendering exported despite changed inputs'],callback_errors=errors,output_directory=record.output_directory)
(out/'smoke_report.json').write_text(json.dumps(report,indent=2))
app.close();print('Smooth Eye GUI smoke passed')
