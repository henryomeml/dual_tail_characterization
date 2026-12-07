"""Generate reproducible pattern examples using one common lane configuration."""
from pathlib import Path
import json
from dual_tail_characterization.test_patterns import CATALOG,with_pattern
from dual_tail_characterization.experiment_config import ExperimentConfig,clear_preset
from dual_tail_characterization.lane_parameters import LaneDraft
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.run_controller import RunRecord,now

root=Path('runs/pattern_validation');root.mkdir(parents=True,exist_ok=True)
records=[]
for name,mode,pattern,offset in [('prbs13q_shared','shared_endpoints','PRBS13Q',8188),('prbs31q_partial','shared_endpoints','PRBS31Q',1000000000),('jp03b_history','history_endpoints','JP03B',59)]:
    raw=clear_preset(mode).to_dict();raw['base'].update(n_symbols=1024,samples_per_ui=64)
    draft=LaneDraft(ExperimentConfig.parse(raw));draft.rows[3].update(kappa=12,phase_shift=.04);draft.rows[12].update(kappa=14,phase_shift=-.03)
    raw=draft.apply().to_dict();raw['pattern']=dict(name=pattern,offset_symbols=offset)
    snapshot=with_pattern(raw,raw["pattern"])
    data=generate_experiment(snapshot)
    record=RunRecord(name,name,snapshot,PlotSettings(time_bins_per_ui=32),str(root/name),'complete',now(),now(),data)
    export_run(record)
    metadata=next(t for t in data.tables if t.source_csv=='pattern_metadata.csv')
    records.append(dict(case=name,metadata=dict(zip(metadata.columns,metadata.rows[0]))))
(root/'profiles_and_captures.json').write_text(json.dumps(dict(profiles=CATALOG,captures=records),indent=2),encoding='utf-8')
print(root.resolve())
