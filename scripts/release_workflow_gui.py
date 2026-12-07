"""Real-Tk generate/analyze/export/reopen workflow, isolated from accepted runs."""
import argparse,json,time
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
import numpy as np
from openpyxl import load_workbook
from dual_tail_characterization.gui import PamApplication
from dual_tail_characterization.experiment_config import SEPARATED_CENTERS_NAME
from dual_tail_characterization.eye_width import EWSettings


def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path('validation_releases/2026-11-28/results/workflow'));args=p.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
 root=tk.Tk();app=PamApplication(root);errors=[];popup=patch('dual_tail_characterization.gui.messagebox.showerror',side_effect=AssertionError('GUI error dialog requested'));popup.start();root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
 def pump():root.update();time.sleep(.01)
 def wait():
  start=time.monotonic()
  while app.controller.busy:
   pump()
   if time.monotonic()-start>600:raise TimeoutError('GUI worker did not complete in 600 seconds')
  for _ in range(12):pump()
  r=app.controller.records[app.controller.selected_id]
  assert not r.error,r.error
  return r
 try:
  app.preset_var.set(SEPARATED_CENTERS_NAME);app.choose_preset();app.fields['output_root'].set(str(out/'generated'))
  app.plot_vars['max_traces'].set('30');app.plot_vars['time_bins_per_ui'].set('64')
  app.generate(compute_eh=True);original=wait();assert original.eh_result is not None
  app.shared_phase_panel.compute();wait();app.shared_phase_panel.compute_timing();wait();app.amplitude_panel.compute();original=wait()
  app.controller.analyze_width_selected(EWSettings(amplitude_source='manual',manual_amplitude=.5,eye_id=0));original=wait()
  assert original.ew_result is not None
  app.change_view('Dual-tail line schematic');pump();original=app.controller.records[original.run_id]
  assert app.figure._dual_tail_geometry['status']=='available'
  wave=original.data.waveform.final.copy()
  app.export_selected();original=wait();source=Path(original.output_directory)
  np.testing.assert_array_equal(wave,original.data.waveform.final)
  app.controller.remove(original.run_id);app.history.delete(original.run_id)
  with patch('dual_tail_characterization.gui.filedialog.askdirectory',return_value=str(source)):
   app.open_saved_run()
  for _ in range(15):pump()
  restored=app.controller.records[app.controller.selected_id]
  assert restored.snapshot==original.snapshot
  assert restored.output_directory!=original.output_directory
  for field in ('eh_result','ew_result','shared_phase_result','eye_timing_result','amplitude_result'):
   assert asdict(getattr(restored,field))==asdict(getattr(original,field)),field
  for name in ('time','final','symbol_indices','symbol_endpoint_values'):
   a=getattr(original.data.waveform,name);b=getattr(restored.data.waveform,name)
   assert a.dtype==b.dtype and a.tobytes()==b.tobytes(),name
  assert len(app.amplitude_panel.eyes.rows)==3
  for gui,row in zip(app.amplitude_panel.eyes.rows,restored.amplitude_result.eyes):assert gui['tail_based_VEC_dB']==row['tail_based_VEC_dB']
  app.change_view('Dual-tail eye-opening overlay');pump();assert app.figure._dual_tail_geometry['status']=='available'
  # Compare identical exports after exercising both views: the EH document
  # deliberately records the selected display view as projection metadata.
  app.change_view('Dual-tail line schematic');pump()
  # Export the restored run, not the editor's input draft, into its separate folder.
  app.export_selected();restored=wait();second=Path(restored.output_directory)
  with np.load(source/'waveform.npz') as a,np.load(second/'waveform.npz') as b:
   for key in a.files:
    if key in b and a[key].dtype.kind in 'biufc':np.testing.assert_array_equal(a[key],b[key])
  histogram_files=0
  for path in source.glob('*raw_counts.npz'):
   other=second/path.name
   if other.exists():
    with np.load(path) as a,np.load(other) as b:
     for key in a.files:np.testing.assert_array_equal(a[key],b[key])
    histogram_files+=1
  assert histogram_files>=2
  for name in ('eye_height_analysis.json','eye_width_analysis.json','shared_phase_analysis.json','eye_timing_analysis.json','amplitude_analysis.json'):
   assert json.loads((source/name).read_text())==json.loads((second/name).read_text()),name
  book=load_workbook(second/'validation_results.xlsx',read_only=True,data_only=True);values=list(book['Eye_Amplitude_Metrics'].values)
  for cells,row in zip(values[1:],restored.amplitude_result.eyes):
   exported=dict(zip(values[0],cells));assert np.isclose(exported['tail_based_VEC_dB'],row['tail_based_VEC_dB'],rtol=0,atol=1e-12)
  book.close();assert not errors,errors
  report=dict(status='passed',generated_run=str(source),reloaded_export=str(second),saved_configuration=str(source/'gui_config.json'),waveform_arrays_bitwise_equal=True,raw_histogram_files_exact=histogram_files,all_five_cached_analysis_groups_exact=True,GUI_JSON_exact=True,XLSX_absolute_tolerance=1e-12,overlay_valid=True,source_not_overwritten=True,callback_errors=errors)
  (out/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))
 finally:popup.stop();app.controller.close();root.destroy()


if __name__=='__main__':main()
