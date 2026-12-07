"""Exercise preset/draft/editor/worker/EH/selected-export paths in real Tk."""
import json
from pathlib import Path
import time
import tkinter as tk
from tkinter import ttk
import numpy as np
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.eh_stress import PRESETS
from dual_tail_characterization.level_component_editor import LevelComponentEditor
from dual_tail_characterization.gui_widgets import RecordDialog

out=Path('runs/eh_stress_gui_smoke');out.mkdir(parents=True,exist_ok=True)
root=tk.Tk();app=PamApplication(root);errors=[];root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
def pump(seconds=.25):
    until=time.monotonic()+seconds
    while time.monotonic()<until:root.update();time.sleep(.01)
def wait():
    deadline=time.monotonic()+180
    while app.controller.busy and time.monotonic()<deadline:pump(.1)
    pump(.2);assert not app.controller.busy
results=[];previous=None
for name in PRESETS:
    app.stress_var.set(name);app.load_stress_preset()
    if previous:
        saved=app.controller.records[previous.run_id]
        assert saved.eh_result is previous.eh_result and saved.snapshot==previous.snapshot
    app.fields['n_symbols'].set('4096');app.fields['output_root'].set(str(out));app.plot_vars['eye_rendering'].set('Raw Counts');app.plot_vars['max_traces'].set('20')
    app.generate_eh_button.invoke();wait();record=app.controller.records[app.controller.selected_id]
    assert record.data and record.eh_result and len(record.eh_result.rows)==9
    assert record.snapshot.to_dict()['stress_preset']==name
    assert record.snapshot.config.n_symbols==4096
    if name=='EH High RJ Closed':assert record.eh_result.rows[-3]['EH']<0 and record.eh_result.rows[-3]['closure_status']=='closed'
    results.append(dict(case=name,run_id=record.run_id,counts=[p['sample_count'] for p in record.eh_result.populations]));previous=record

# Use both levels of Apply: row dialog, then parent component draft.
app.stress_var.set('EH High RJ Small Opening');app.load_stress_preset();app.fields['n_symbols'].set('4096');app.fields['output_root'].set(str(out))
app.edit_level_components();editor=next(w for w in root.winfo_children() if isinstance(w,LevelComponentEditor))
index=next(i for i,r in enumerate(editor.rows) if r['level_id']==3)
editor.edit(index)
dialog=next(w for w in editor.winfo_children() if isinstance(w,RecordDialog))
def descendants(widget):
    for child in widget.winfo_children():yield child;yield from descendants(child)
label=next(w for w in descendants(dialog) if isinstance(w,ttk.Label) and w.cget('text')=='sigma')
entry=label.master.grid_slaves(row=int(label.grid_info()['row']),column=1)[0]
entry.delete(0,'end');entry.insert(0,'.31')
next(w for w in descendants(dialog) if isinstance(w,ttk.Button) and w.cget('text')=='Apply').invoke()
assert editor.rows[index]['sigma']==.31
editor.apply();assert app.gather_snapshot().to_dict()['level_components'][index]['sigma']==.31
app.config_section.set('Level Properties')
from tkinter import messagebox
messages=[];original_info=messagebox.showinfo
messagebox.showinfo=lambda *args,**kwargs:messages.append(args)
app.import_csv();messagebox.showinfo=original_info
assert messages and 'Explicit components' in messages[0][0]
app.generate_eh_button.invoke();wait();record=app.controller.records[app.controller.selected_id]
assert record.eh_result and all(sd==.31 for sd in record.data.arrays['endpoint_sigmas'][record.data.waveform.symbol_indices==3])
result=record.eh_result;wave=record.data.waveform.final.copy()
for mode in ('Smooth Eye','Raw Counts'):
    app.plot_vars['eye_rendering'].set(mode);pump(.7)
    assert app.controller.records[record.run_id].eh_result is result
np.testing.assert_array_equal(wave,record.data.waveform.final)
app.fields['seed'].set('999');pump(.3);assert app.controller.is_stale(app.controller.records[record.run_id])
app.export_selected();wait();folder=Path(record.output_directory)
snapshot=json.loads((folder/'gui_config.json').read_text());analysis=json.loads((folder/'eye_height_analysis.json').read_text())
assert snapshot['base']['seed']==123 and snapshot['level_components'][index]['sigma']==.31
assert analysis['settings']['component_counts']==[1,1,1,1]
assert analysis['rows']==list(result.rows)
assert (folder/'configured_level_components.csv').exists()
assert not errors
(out/'smoke_report.json').write_text(json.dumps(dict(status='pass',cases=results,edited_run_output=str(folder),checks=['all five presets runnable individually','draft load preserves saved runs','row Apply plus component Apply commits sigma','generation uses committed edited component','new run selected and EH refreshed','Raw Counts/Smooth Eye preserve results','selected-run export ignores later draft seed edit'],callback_errors=errors),indent=2))
app.close();print('EH stress GUI smoke passed')
