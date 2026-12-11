import argparse
import json
from dataclasses import replace
from pathlib import Path
from .config import Config
from .waveform import generate_waveform
from .export import save_run


def main():
    parser = argparse.ArgumentParser(description="Continuous PAM waveform and paired eye views")
    parser.add_argument("--experiment-config",type=Path,help="Complete GUI configuration, including test pattern and lane settings")
    parser.add_argument("--test-pattern",help="Pattern backend ID (e.g. PRBS13Q, PRBS31Q, JP03A, custom_square)")
    parser.add_argument("--pattern-json",type=Path,help="Pattern settings JSON; waveform/levels remain independent")
    parser.add_argument("--pattern-offset",type=int,help="Start offset in symbols, separate from --phase-ui")
    parser.add_argument("--symbols",type=int,help="Requested symbols for a pattern/experiment run")
    parser.add_argument("--list-patterns",action="store_true",help="List verified profiles and unavailable pattern reasons")
    parser.add_argument("--config", type=Path, help="JSON Config fields")
    parser.add_argument("--shared-endpoint-demo", action="store_true", help="Generate the customized shared-symbol-endpoint PAM4 validation run and workbook")
    parser.add_argument("--output", type=Path, default=Path("runs/default"))
    parser.add_argument("--examples", action="store_true", help="Generate three documented demonstration cases")
    parser.add_argument("--mode", choices=["density", "overlay"], default="density")
    parser.add_argument("--phase-ui", type=float, help="Display offset (default Config: 0): start=b_k-0.5T+phase*T; positive moves boundaries left")
    parser.add_argument("--amplitude-bins", type=int, default=64)
    parser.add_argument("--time-bins-per-ui", type=int, help="Density time bins/UI; at most samples/UI (default: one bin/sample phase)")
    parser.add_argument("--no-reference-lines", action="store_true")
    parser.add_argument("--csv-ui", type=float, nargs=2, metavar=("START", "END"))
    args = parser.parse_args()
    if args.list_patterns:
        from .test_patterns import CATALOG
        print(json.dumps(CATALOG,indent=2));return
    if args.experiment_config or args.test_pattern or args.pattern_json or args.pattern_offset is not None or args.symbols is not None:
        if args.examples or args.config or args.shared_endpoint_demo or args.csv_ui is not None:
            parser.error("Pattern/experiment flags cannot be combined with legacy --config, --examples, --shared-endpoint-demo or --csv-ui")
        from .experiment_config import ExperimentConfig, clear_preset
        from .experiment_backend import generate_experiment
        from .experiment_export import export_run
        from .experiment_plotting import PlotSettings
        from .run_controller import RunRecord, now
        raw=json.loads(args.experiment_config.read_text(encoding="utf-8")) if args.experiment_config else clear_preset().to_dict()
        if args.pattern_json:raw["pattern"]=json.loads(args.pattern_json.read_text(encoding="utf-8"))
        if args.test_pattern:
            raw["pattern"]=dict(raw.get("pattern",{}),name=args.test_pattern)
        if args.pattern_offset is not None:
            if "pattern" not in raw:parser.error("--pattern-offset requires a selected pattern")
            raw["pattern"]["offset_symbols"]=args.pattern_offset
        if args.symbols is not None:raw["base"]["n_symbols"]=args.symbols
        try:
            if raw.get("pattern"):
                from .test_patterns import with_pattern
                snapshot=with_pattern(raw,raw["pattern"])
            else:snapshot=ExperimentConfig.parse(raw)
            settings=PlotSettings(view="1UI pattern" if snapshot.mode=="independent_lanes" else "2UI eye",
                style="traces" if args.mode=="overlay" else "combined",eye_rendering="Smooth Eye" if args.mode=="overlay" else "Raw Counts",display_phase=args.phase_ui or 0.,
                amplitude_bins=args.amplitude_bins,time_bins_per_ui=args.time_bins_per_ui or min(64,snapshot.config.samples_per_ui),
                reference_lines=not args.no_reference_lines,lane_end=len(snapshot.config.levels)-1)
            record=RunRecord("cli_pattern","cli_pattern",snapshot,settings,str(args.output),"complete",now(),now(),generate_experiment(snapshot))
            print(export_run(record))
        except (ValueError,TypeError) as exc:parser.error(str(exc))
        return
    if args.shared_endpoint_demo:
        if args.examples or args.config:
            parser.error("--shared-endpoint-demo cannot be combined with --examples or --config")
        if (args.phase_ui is not None or args.csv_ui is not None or args.mode != "density" or args.amplitude_bins != 64
                or args.time_bins_per_ui is not None or args.no_reference_lines):
            parser.error("--shared-endpoint-demo uses fixed initial benchmark settings; use --config for customized waveform/render settings")
        from .shared_endpoint_demo import run_demo
        print(run_demo(args.output if args.output != Path("runs/default") else Path("runs/shared_endpoints_pam4")))
        return
    rendering = dict(amplitude_bins=args.amplitude_bins, time_bins_per_ui=args.time_bins_per_ui,
                     reference_lines=not args.no_reference_lines)
    if args.examples and args.config:
        parser.error("--examples and --config are mutually exclusive")
    if args.examples:
        cases = [("clean_pam4", Config(), "Clean PAM4: 0.20 UI logistic transition; no channel or noise."),
                 ("unequal_pam4", Config(levels=(-.05, 1.25, 2.20, 2.90)), "Unequal-level clean PAM4."),
                 ("isi_demo", Config(channel_bandwidth_hz=2e9, noise_std=.035),
                  "Illustrative bandwidth-limited simulation, not a calibrated optical-link simulation. 2 GHz first-order channel; Gaussian noise sigma 0.035 arbitrary units.")]
        for name, config, description in cases:
            if args.phase_ui is not None:
                config = replace(config, display_phase_ui=args.phase_ui)
            print(save_run(generate_waveform(config), args.output / name, args.mode, description, args.csv_ui, **rendering))
    else:
        config = Config(**json.loads(args.config.read_text(encoding="utf-8"))) if args.config else Config()
        if args.phase_ui is not None:
            config = replace(config, display_phase_ui=args.phase_ui)
        print(save_run(generate_waveform(config), args.output, args.mode, csv_interval_ui=args.csv_ui, **rendering))


if __name__ == "__main__":
    main()
