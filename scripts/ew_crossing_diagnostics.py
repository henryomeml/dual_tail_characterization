"""Replot the saved clean PAM4 EW result without regenerating or refitting."""
import argparse,json
from pathlib import Path
from types import SimpleNamespace
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from openpyxl import load_workbook
from dual_tail_characterization.eye_width import EWResult,EWSettings,crossing_classes,width_tables
from dual_tail_characterization.eye_width_plotting import plot_width
from dual_tail_characterization.validation_workbook import RunTable,write_workbook


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source',default='runs/ew_validation/waveforms/clean_pam4');parser.add_argument('--output',default='runs/ew_crossing_diagnostics');args=parser.parse_args()
    source=Path(args.source);out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    raw=json.loads((source/'eye_width_analysis.json').read_text())
    result=EWResult(EWSettings(**raw['settings']),tuple(raw['rows']),tuple(raw['crossings']),tuple(raw['event_status']),tuple(raw['components']))
    record=SimpleNamespace(ew_result=result,ew_settings=result.settings,eh_result=None)
    classes=crossing_classes(result);checks=[]
    for eye in sorted({r['eye_id'] for r in result.rows}):
        rows={r['estimate_type']:r for r in result.rows if r['eye_id']==eye}
        for side,key in [('left','ell_ui'),('right','r_ui')]:
            groups=[r for r in classes if r['eye_id']==eye and r['edge']==side]
            for metric in ['eligible','accepted','missing','ambiguous','invalid_support']:
                assert sum(c[metric+'_count'] for c in groups)==rows['empirical'][side+'_'+metric]
            assert abs(sum(c['accepted_share'] for c in groups)-1)<1e-12
            checks.append(dict(eye_id=eye,edge=side,empirical_boundary_ui=rows['empirical'][key],fitted_boundary_ui=rows['fitted'][key],delta_ui=rows['fitted'][key]-rows['empirical'][key]))
        fig=Figure(figsize=(13,10),dpi=150);FigureCanvasAgg(fig);plot_width(fig,record,eye)
        for col,key in [(0,'ell_ui'),(1,'r_ui')]:
            for ax in [fig.axes[col*3],fig.axes[col*3+1],fig.axes[col*3+2]]:
                markers=[line.get_xdata()[0] for line in ax.lines if line.get_label().startswith(('empirical:','fitted:'))]
                assert markers==[rows['empirical'][key],rows['fitted'][key]]
        fig.savefig(out/f'ew_eye_{eye}_diagnostics.png');fig.clear()
    # Keep all existing workbook sheets and add the same reusable export table.
    book=load_workbook(source/'validation_results.xlsx',read_only=True,data_only=True);tables=[]
    for sheet in book:
        if sheet.title=='EW_Crossing_Classes':continue
        values=iter(sheet.values);header=next(values,());records=[dict(zip(header,row)) for row in values]
        tables.append(RunTable.from_records(sheet.title+'.csv',sheet.title,records))
    book.close()
    table=next(t.export_table() for t in width_tables(result) if t.sheet_name=='EW_Crossing_Classes');table.write_csv(out);tables.append(table);write_workbook(tables,out)
    (out/'verification.json').write_text(json.dumps(dict(source=str(source.resolve()),counts_reconcile=True,boundary_markers_match=True,boundaries=checks),indent=2))
    bottom=checks[:2];narrowing=bottom[0]['delta_ui']-bottom[1]['delta_ui']
    left_last=next(c for c in classes if c['eye_id']==0 and c['edge']=='left' and c['transition_class']=='3->0')
    right_first=next(c for c in classes if c['eye_id']==0 and c['edge']=='right' and c['transition_class']=='0->3')
    report=f"""# Clean PAM4 EW crossing diagnostics

Source: `{source.resolve()}`. Reused saved accepted event records, fitted component parameters and reported boundaries. No extraction, fit or EW calculation was changed or rerun.

Bottom eye at 1%: left empirical {bottom[0]['empirical_boundary_ui']:.9f} UI, fitted {bottom[0]['fitted_boundary_ui']:.9f} UI; right empirical {bottom[1]['empirical_boundary_ui']:.9f} UI, fitted {bottom[1]['fitted_boundary_ui']:.9f} UI. Fitted EW narrows by {narrowing:.9f} UI.

The deterministic transition classes form discrete clusters. The pooled single-Gaussian fit allocates probability to empty gaps and beyond the observed cluster support. The empirical tail is a staircase, not evidence of a shallow continuous tail. Tiny within-class numerical spread can arise from projecting source times onto the common clock. This is a model mismatch: the fitted distribution family needs reconsideration for this deterministic run. In the next step evaluate a discrete/class-aware model rather than changing crossing extraction or moving empirical quantiles. No fit change is included here.

Bottom eye has {left_last['edge_accepted_count']} accepted crossings on each edge and no exclusions. Its last left class (3->0 falling) contributes {left_last['accepted_count']} crossings ({100*left_last['accepted_share']:.3f}%); its first right class (0->3 rising) contributes {right_first['accepted_count']} crossings ({100*right_first['accepted_share']:.3f}%). These clusters jump across the 1% target.

All class eligible, accepted, missing, ambiguous and invalid-support counts reconcile with the existing per-edge diagnostics. Shares sum to one using all accepted crossings of each eye and edge. Every plotted boundary marker was checked against the saved result. Full and zoomed probabilities and class strips share the time axis separately for each edge. The ECDF retains exact floating-point ties without rounding. Strip counts combine visually indistinguishable positions into 600 display columns only; numerical class statistics remain exact.

Files: `ew_eye_0_diagnostics.png` through `ew_eye_2_diagnostics.png`, `ew_crossing_classes.csv`, `validation_results.xlsx` (EW_Crossing_Classes), `verification.json`.

Reproduce: `.\\.venv\\Scripts\\python.exe scripts/ew_crossing_diagnostics.py`
"""
    (out/'report.md').write_text(report,encoding='utf-8');print(report)

if __name__=='__main__':main()
