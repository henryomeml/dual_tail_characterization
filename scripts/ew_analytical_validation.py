"""Validate analytical connector timings against the unchanged saved clean run."""
import argparse,json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from openpyxl import load_workbook
from dual_tail_characterization.eye_width import EWResult,EWSettings
from dual_tail_characterization.experiment_config import ExperimentConfig
from dual_tail_characterization.ew_analytical import analytical_reference,analytical_tables
from dual_tail_characterization.eye_width_plotting import plot_width
from dual_tail_characterization.validation_workbook import RunTable,write_workbook


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source',default='runs/ew_validation/waveforms/clean_pam4');parser.add_argument('--output',default='runs/ew_analytical_validation');args=parser.parse_args()
    source=Path(args.source);out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    raw=json.loads((source/'eye_width_analysis.json').read_text());original=json.dumps(raw,sort_keys=True)
    result=EWResult(EWSettings(**raw['settings']),tuple(raw['rows']),tuple(raw['crossings']),tuple(raw['event_status']),tuple(raw['components']))
    snapshot=ExperimentConfig.parse(json.loads((source/'gui_config.json').read_text()))
    reference=analytical_reference(snapshot,result)
    assert all(c['status']=='valid' for c in reference['classes'])
    for c in reference['classes']:
        events=[e for e in result.crossings if e['eye_id']==c['eye_id'] and e['side']==c['edge'] and e['start_level_id']==c['start_level_id'] and e['end_level_id']==c['end_level_id'] and e['acceptance_status']=='accepted']
        residuals=np.array([e['crossing_time_ui']-c['analytical_time_ui'] for e in events])
        c['observed_residual_min_ui']=float(min(residuals));c['observed_residual_max_ui']=float(max(residuals))
        c['max_residual_after_sampling_prediction_ui']=float(max(abs(e['crossing_time_ui']-c['predicted_sampled_time_ui']) for e in events))
        assert c['max_residual_after_sampling_prediction_ui']<5e-12
    record=SimpleNamespace(ew_result=result,ew_settings=result.settings,eh_result=None,snapshot=snapshot,ew_analytical_reference=reference)
    for eye in range(len(snapshot.config.levels)-1):
        fig=Figure(figsize=(13,10),dpi=150);FigureCanvasAgg(fig);plot_width(fig,record,eye)
        for col,side in enumerate(['left','right']):
            b=next(b for b in reference['boundaries'] if b['eye_id']==eye and b['edge']==side)
            for ax in fig.axes[col*3:col*3+3]:
                marker=next(l for l in ax.lines if l.get_label().startswith('analytical:'))
                assert marker.get_xdata()[0]==b['reference_boundary_ui']
        fig.savefig(out/f'ew_eye_{eye}_diagnostics.png');fig.clear()
    tables=[t.export_table() for t in analytical_tables(reference)]
    for table in tables:table.write_csv(out)
    book=load_workbook(source/'validation_results.xlsx',read_only=True,data_only=True)
    existing=[]
    for sheet in book:
        if sheet.title in [t.sheet_name for t in tables]:continue
        values=iter(sheet.values);header=next(values,());existing.append(RunTable.from_records(sheet.title+'.csv',sheet.title,[dict(zip(header,row)) for row in values]))
    book.close();write_workbook(existing+tables,out)
    (out/'ew_analytical_reference.json').write_text(json.dumps(reference,indent=2,allow_nan=False))
    assert original==json.dumps(json.loads((source/'eye_width_analysis.json').read_text()),sort_keys=True)
    lines=['# Analytical deterministic PAM4 EW validation','',reference['label'],f'Source: {source.resolve()}','',
           'Locations come from the closed-form inverse of the endpoint-normalized tanh logistic and its rational midpoint mapping. In the shared-endpoint generator segment s begins at s+0.5 UI; the eye origin for central symbol k is k-0.5 UI. Thus the local phase maps to u on the left and 1+u on the right. Recorded source clocks are checked against this configuration.',
           '', '## Individual boundary comparisons','', '| Eye | Edge | Reference UI | Empirical UI | Empirical minus reference | Fitted UI | Fitted minus reference | F before / at | Classes |','|---|---|---|---|---|---|---|---|---|']
    for b in reference['boundaries']:
        lines.append(f"| {b['eye_id']} | {b['edge']} | {b['reference_boundary_ui']:.9f} | {b['empirical_boundary_ui']:.9f} | {b['empirical_minus_reference_ui']:+.9f} | {b['fitted_boundary_ui']:.9f} | {b['fitted_minus_reference_ui']:+.9f} | {b['cdf_before']:.6f} / {b['cdf_at']:.6f} | {b['contributing_classes']} |")
    lines+=['','The analytical inverse uses the step containing the target. The empirical estimator remains NumPy linear/type 7. Here the targets lie inside deterministic class clusters: interpolation of order statistics does not select a gap between clusters. The remaining empirical/reference residual is consistent with sampled linear crossing interpolation, not a quantile-convention shift.','',
            '## Widths after checking boundaries','', '| Eye | Reference EW UI | Empirical EW UI | Fitted EW UI |','|---|---|---|---|']
    for w in reference['widths']:lines.append(f"| {w['eye_id']} | {w['reference_EW_ui']:.9f} | {w['empirical_EW_ui']:.9f} | {w['fitted_EW_ui']:.9f} |")
    maximum=max(c['max_residual_after_sampling_prediction_ui'] for c in reference['classes'])
    (out/'verification.json').write_text(json.dumps(dict(source_unchanged=True,all_classes_unique_and_valid=True,plotted_reference_markers_match=True,max_residual_after_sampling_prediction_ui=maximum,eye_count=len(reference['widths']),boundary_count=len(reference['boundaries']),class_count=len(reference['classes'])),indent=2))
    lines+=['',f'All class crossings are unique on the configured half-open segment. All accepted counts are retained as observed weights, separately by eye/edge; no mass is discarded or renormalized after a mismatch. Maximum observed residual after the independently evaluated sampling/interpolation prediction: {maximum:.3g} UI.',
            '', 'The bottom eye selects 3->0 falling on the left and 0->3 rising on the right. The reference confirms discrete clusters and unsupported Gaussian tail mass; this supports examining the fit family next. No fit/component-count change is included.',
            '', 'Scope: deterministic shared-endpoint connectors with one configured parameter set per ordered pair. Contextual, mixture, noisy and filtered generators are explicitly flagged unavailable, rather than collapsing parameter-dependent classes. Invalid class/clock configurations invalidate the edge reference and remain in the class export.',
            '', 'Reproduce: `./.venv/Scripts/python.exe scripts/ew_analytical_validation.py`. GUI: `./run_gui.bat`, compute EW, then select the Eye Width plot. The saved-run script never regenerates or refits the waveform.']
    (out/'report.md').write_text('\n'.join(lines),encoding='utf-8');print('\n'.join(lines))

if __name__=='__main__':main()
