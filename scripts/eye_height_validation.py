"""Reproduce fixed-phase EH Gaussian/mixture and continuous PAM4 validation."""
import argparse
from dataclasses import replace,asdict
import json
from pathlib import Path
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from dual_tail_characterization.eye_height import EHSettings,analyze_populations,analyze_run,result_tables
from dual_tail_characterization.level_analysis import Components
from dual_tail_characterization.experiment_config import clear_preset,ExperimentConfig
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.experiment_plotting import PlotSettings,render_run
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.run_controller import RunRecord
from dual_tail_characterization.validation_workbook import write_workbook,RunTable


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('runs/eye_height_validation'))
    parser.add_argument('--samples-per-level',type=int,default=40000)
    args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    settings=EHSettings();rng=np.random.default_rng(8723);all_rows=[];all_components=[];population_arrays={}
    for scenario in ('gaussian','unequal_gaussian','top_broadened','bottom_split'):
        # Hold all unchanged populations' random draws fixed across experiments.
        rng=np.random.default_rng(8723)
        refs=[Components([1],[j],[.1]) for j in range(4)]
        current=settings
        if scenario=='unequal_gaussian':
            refs=[Components([1],[j],[sd]) for j,sd in enumerate((.07,.13,.08,.16))]
            current=replace(settings,alpha_lower=.023,alpha_upper=.007)
        if scenario=='top_broadened':refs[3]=Components([1],[3],[.2])
        if scenario=='bottom_split':refs[0]=Components([.5,.5],[-.2,.2],[.1,.1]);current=replace(settings,component_counts=(2,1,1,1))
        samples=[]
        for j,p in enumerate(refs):
            labels=rng.choice(len(p.weights),args.samples_per_level,p=p.weights)
            x=np.asarray(p.means)[labels]+np.asarray(p.sigmas)[labels]*rng.standard_normal(args.samples_per_level)
            samples.append(x);population_arrays[f'{scenario}_level_{j}']=x;population_arrays[f'{scenario}_component_labels_{j}']=labels
        result=analyze_populations(samples,refs,current,run_id=scenario,unit='V',population='direct prescribed-distribution draws; no continuous waveform/filtering')
        all_rows.extend(result.rows);all_components.extend(result.components)
        folder=out/scenario;folder.mkdir(exist_ok=True)
        tables=[t.export_table() for t in result_tables(result)]
        for t in tables:t.write_csv(folder)
        write_workbook(tables,folder)
    np.savez_compressed(out/'controlled_populations.npz',**population_arrays)
    for name,rows in (('controlled_comparison',all_rows),('controlled_components',all_components)):
        RunTable.from_records(f'{name}.csv',name[:31],rows).write_csv(out)
    (out/'controlled_comparison.json').write_text(json.dumps(all_rows,indent=2,allow_nan=False),encoding='utf-8')
    raw=clear_preset().to_dict();raw['base'].update(n_symbols=20000,samples_per_ui=32,seed=123,amplitude_unit='V')
    for level in raw['levels']:level['sigma']=.1
    snapshot=ExperimentConfig.parse(raw)
    record=RunRecord('continuous_pam4_validation','eh-validation',snapshot,PlotSettings(view='Eye Height',max_traces=100,time_bins_per_ui=32,eh_overlay=True),str(out/'continuous_pam4'),'complete','reproducible seed 123',data=generate_experiment(snapshot))
    result=analyze_run(record,settings);record=replace(record,eh_settings=settings,eh_result=result)
    export_run(record)
    figure=Figure(figsize=(12,4),dpi=150);FigureCanvasAgg(figure)
    for index,kind in enumerate(('prescribed','empirical','fitted')):
        ax=figure.add_subplot(1,3,index+1)
        for i,scenario in enumerate(('gaussian','top_broadened','bottom_split')):
            rows=[r for r in all_rows if r['run_id']==scenario and r['estimate_type']==kind]
            ax.plot([r['eye_id'] for r in rows],[r['EH'] for r in rows],marker='o',label=scenario)
        ax.set(title=kind,xlabel='Eye ID',ylabel='Signed EH (V)',xticks=[0,1,2]);ax.grid(alpha=.2);ax.legend(fontsize=7)
    figure.tight_layout();figure.savefig(out/'controlled_EH_comparison.png')
    manifest=dict(seed_controlled=8723,samples_per_level=args.samples_per_level,continuous_seed=123,continuous_symbols=20000,measurement_settings=asdict(settings),controlled_population='prescribed mixture draws, separate from waveform',component_assignment='independent random labels; between-component statistical structure, no physical deterministic attribution',fit_initialization='data-only, known K; prescribed parameters and labels never passed to fitter',continuous_run=str(out/'continuous_pam4'),unsupported='EW, BER/SER and automatic K selection; post-filter and non-endpoint prescribed reference unavailable',continuous_EH=list(result.rows))
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2,allow_nan=False),encoding='utf-8')
    print(f'Validation exported to {out.resolve()}')


if __name__=='__main__':main()
