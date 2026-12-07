"""Open an archived validated run in real Tk, inspect, and export locally."""
import json,time,tkinter as tk
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
import numpy as np
from openpyxl import load_workbook
from dual_tail_characterization.gui import PamApplication

def main():
    root_path=Path.cwd();out=root_path/'migration/2026-11-28'
    source=root_path/'validation_releases/2026-11-28/results/workflow/generated/run_20261128_140813_73e941d1'
    target=out/'archived_export';assert not target.exists()
    root=tk.Tk();app=PamApplication(root);errors=[]
    root.report_callback_exception=lambda kind,value,trace:errors.append(str(value))
    def pump():root.update();time.sleep(.01)
    original_open=app.controller.open_saved
    def local_open(directory):return original_open(directory,output_directory=target)
    try:
        with patch('dual_tail_characterization.gui.filedialog.askdirectory',return_value=str(source)),patch.object(app.controller,'open_saved',side_effect=local_open),patch('dual_tail_characterization.gui.messagebox.showerror',side_effect=AssertionError('GUI error dialog')):
            app.open_saved_run()
        for _ in range(10):pump()
        r=app.controller.records[app.controller.selected_id]
        assert Path(r.output_directory).is_relative_to(root_path)
        app.fields['output_root'].set(str(root_path/'runs/gui'))
        baseline={k:asdict(getattr(r,k)) for k in ('eh_result','ew_result','shared_phase_result','eye_timing_result','amplitude_result')}
        samples=r.data.waveform.final.copy()
        for view in ('Dual-tail eye-opening overlay','Dual-tail line schematic'):
            app.change_view(view);pump();assert app.figure._dual_tail_geometry['status']=='available'
        assert len(app.amplitude_panel.eyes.rows)==3
        for gui,row in zip(app.amplitude_panel.eyes.rows,r.amplitude_result.eyes):assert gui['tail_based_VEC_dB']==row['tail_based_VEC_dB']
        app.export_selected();start=time.monotonic()
        while app.controller.busy:
            pump();assert time.monotonic()-start<600,'Export timeout'
        for _ in range(12):pump()
        r=app.controller.records[r.run_id];assert not r.error,r.error
        np.testing.assert_array_equal(samples,r.data.waveform.final)
        for k,v in baseline.items():assert asdict(getattr(r,k))==v,k
        for name in ('eye_height_analysis.json','eye_width_analysis.json','shared_phase_analysis.json','eye_timing_analysis.json','amplitude_analysis.json'):
            assert json.loads((source/name).read_text())==json.loads((target/name).read_text()),name
        book=load_workbook(target/'validation_results.xlsx',read_only=True,data_only=True)
        rows=list(book['Eye_Amplitude_Metrics'].values)
        for cells,row in zip(rows[1:],r.amplitude_result.eyes):
            assert np.isclose(dict(zip(rows[0],cells))['tail_based_VEC_dB'],row['tail_based_VEC_dB'],rtol=0,atol=1e-12)
        book.close();assert not errors,errors
        report=dict(status='passed',source=str(source),export=str(target),all_five_analysis_groups_exact=True,
                    waveform_exact=True,GUI_JSON_exact=True,XLSX_absolute_tolerance=1e-12,
                    overlays_available=True,callback_errors=errors,output_under_new_root=True)
        (out/'archived_gui_verification.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
    finally:app.controller.close();root.destroy()

if __name__=='__main__':main()
