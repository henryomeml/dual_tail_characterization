"""Small continuous PAM2 and customized independent-lane validation runs."""
from pathlib import Path
from dual_tail_characterization.experiment_config import preset, ExperimentConfig
from dual_tail_characterization.lane_parameters import LaneDraft, update_shared_levels, independent_copy
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.experiment_export import export_run
from dual_tail_characterization.experiment_plotting import PlotSettings
from dual_tail_characterization.run_controller import RunRecord, now

root=Path("runs/pam2_validation")
raw=preset("shared_endpoints",2).to_dict();raw["base"].update(n_symbols=1000,samples_per_ui=64)
base=update_shared_levels(ExperimentConfig.parse(raw),{0:{"mean":-.1,"sigma":.025},1:{"mean":1.1,"sigma":.05}})
for name in ("random_nrz","alternating_nrz","custom_independent_lanes"):
    snapshot=base
    if name=="alternating_nrz":
        raw=base.to_dict();raw["base"].update(symbol_mode="explicit",sequence=[0,1]*500)
        snapshot=ExperimentConfig.parse(raw)
    if name=="custom_independent_lanes":
        draft=LaneDraft(independent_copy(base));draft.rows[1].update(mean_start=-.15,mean_end=1.15,sigma_start=.02,sigma_end=.08)
        snapshot=draft.apply()
    settings=PlotSettings(lane_end=1,time_bins_per_ui=32,view="1UI pattern" if name=="custom_independent_lanes" else "2UI eye")
    record=RunRecord(name,name,snapshot,settings,str(root/name),"complete",now(),now(),generate_experiment(snapshot))
    export_run(record)
print(root.resolve())
