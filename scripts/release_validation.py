"""Run the established release validation cases without overwriting references."""
import argparse,json,subprocess,sys,time
from pathlib import Path


def commands(base):
    o=lambda name:str(base/name)
    py=sys.executable
    return [
        ('EH_known_references',[py,'scripts/eye_height_validation.py','--output',o('eh')]),
        ('EH_stress',[py,'scripts/eh_stress_study.py','--output',o('eh_stress')]),
        ('EW_known_and_deterministic',[py,'scripts/ew_validation.py','--output',o('ew')]),
        ('EW_analytical',[py,'scripts/ew_analytical_validation.py','--source',o('ew/waveforms/clean_pam4'),'--output',o('ew_analytical')]),
        ('EW_crossing_classes',[py,'scripts/ew_crossing_diagnostics.py','--source',o('ew/waveforms/clean_pam4'),'--output',o('ew_classes')]),
        ('EW_uniform',[py,'scripts/ew_waveform_stress.py','--source',o('ew/waveforms/clean_pam4'),'--output',o('ew_uniform'),'--law','uniform']),
        ('EW_uniform_export_check',[py,'scripts/verify_ew_waveform_stress.py','--output',o('ew_uniform')]),
        ('EW_beta22',[py,'scripts/ew_waveform_stress.py','--source',o('ew/waveforms/clean_pam4'),'--output',o('ew_beta22'),'--law','beta22','--uniform-benchmark',o('ew_uniform')]),
        ('EW_beta22_export_check',[py,'scripts/verify_ew_waveform_stress.py','--output',o('ew_beta22')]),
        ('Task1_shared_phase',[py,'scripts/shared_phase_validation.py','--output',o('task1')]),
        ('Task2_geometry',[py,'scripts/eye_timing_validation.py','--output',o('task2')]),
        ('Task2_separated_centers',[py,'scripts/separated_centers_validation.py','--output',o('separated')]),
        ('Task3_amplitude',[py,'scripts/amplitude_validation.py','--output',o('task3'),'--symmetric-run',o('task2/symmetric'),'--separated-run',o('separated')]),
        ('Task3_VEC_correction',[py,'scripts/correct_vec_reports.py','--run-dir','drawings/dual_tail_overlay','--output-dir',o('vec')]),
        ('Task3_output_matrices',[py,'scripts/draw_output_matrices.py','--run-dir',o('vec'),'--output-dir',o('matrices'),'--figure-start','8']),
        ('Overlay_archived_reanalysis',[py,'scripts/dual_tail_overlay_validation.py','--source-run',o('task3/separated'),'--output-dir',o('overlay')]),
    ]


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path('validation_releases/2026-11-28/results'));p.add_argument('--only',nargs='*');args=p.parse_args()
    base=args.output.resolve();base.mkdir(parents=True,exist_ok=True);logdir=base.parent/'logs';logdir.mkdir(exist_ok=True)
    path=base.parent/'case_execution.json';records=json.loads(path.read_text()) if path.exists() else []
    for name,command in commands(base):
        if args.only and name not in args.only:continue
        entry=dict(name=name,command=command,status='running',started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),log=str(logdir/(name+'.log')))
        records.append(entry);path.write_text(json.dumps(records,indent=2),encoding='utf-8')
        start=time.monotonic();print('START '+name,flush=True)
        with Path(entry['log']).open('w',encoding='utf-8') as log:
            r=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
        entry.update(returncode=r.returncode,status='passed' if r.returncode==0 else 'failed',elapsed_seconds=time.monotonic()-start)
        path.write_text(json.dumps(records,indent=2),encoding='utf-8');print(entry['status'].upper()+' '+name,flush=True)
    print('Validation case execution finished',flush=True)


if __name__=='__main__':main()
