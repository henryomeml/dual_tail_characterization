"""Archived reanalysis and regeneration checks, exact and tolerant comparisons separate."""
import argparse,json
from pathlib import Path
from dataclasses import asdict,fields,replace
import numpy as np
from dual_tail_characterization.run_io import load_saved_run
from dual_tail_characterization.experiment_backend import generate_experiment
from dual_tail_characterization.shared_phase import refine_shared_phase
from dual_tail_characterization.eye_timing import compute_eye_timing
from dual_tail_characterization.amplitude_metrics import compute_amplitude_metrics
from dual_tail_characterization.vec import tail_based_vec


def main():
 p=argparse.ArgumentParser();p.add_argument('--source',type=Path,default=Path('drawings/dual_tail_overlay'));p.add_argument('--output',type=Path,default=Path('validation_releases/2026-11-28/results/reproducibility'));args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
 old=load_saved_run(args.source,output_directory=args.output/'unused_export');exact=[];tolerant=[]
 sp=refine_shared_phase(old,old.shared_phase_settings)
 assert asdict(sp)==asdict(old.shared_phase_result)
 exact.append(dict(check='Archived waveform reanalysis: Task 1 entire result',expected='saved shared_phase_analysis.json',measured='exactly equal',tolerance=0))
 r=replace(old,shared_phase_result=sp);timing=compute_eye_timing(r)
 assert asdict(timing)==asdict(old.eye_timing_result)
 exact.append(dict(check='Archived waveform reanalysis: Task 2 entire result',expected='saved eye_timing_analysis.json',measured='exactly equal',tolerance=0))
 amplitude=compute_amplitude_metrics(r)
 for current,prior in zip(amplitude.levels,old.amplitude_result.levels):assert current==prior
 for current,prior in zip(amplitude.eyes,old.amplitude_result.eyes):
  for k in ('EH','mean_spacing','amplitude_Q','pair_SNR','pair_SNR_dB','lower_sample_count','upper_sample_count'):assert current[k]==prior[k]
 exact.append(dict(check='Archived Task 3 unchanged moments, EH, Q and SNR',expected='accepted saved values',measured='exactly equal',tolerance=0))
 assert all(row['tail_based_VEC_dB'] is None for row in amplitude.eyes)
 exact.append(dict(check='Unclassified historical voltage is not silently assigned a VEC convention',expected='unavailable',measured='unavailable',tolerance=None))
 expected=[2.7036748606258083,3.504223200674047,2.662901260722394]
 for row,value in zip(amplitude.eyes,expected):
  actual=tail_based_vec(row['mean_spacing'],row['EH'],unit='V',amplitude_quantity='electrical_voltage',common_impedance_reference='Explicit authorized voltage validation common-impedance convention')['tail_based_VEC_dB']
  error=actual-value;assert abs(error)<=1e-12
  tolerant.append(dict(check=f"Corrected VEC eye {row['eye_id']}",expected=value,measured=actual,signed_error=error,tolerance=1e-12,unit='dB',basis='Previously accepted Claim 16 values; no baseline replacement'))
 regenerated=generate_experiment(old.snapshot)
 for f in fields(old.data.waveform):
  a=getattr(old.data.waveform,f.name);b=getattr(regenerated.waveform,f.name)
  if isinstance(a,np.ndarray):
   assert a.dtype==b.dtype and a.shape==b.shape and a.tobytes()==b.tobytes(),f.name
   exact.append(dict(check='Regenerated waveform array '+f.name,expected='archived bytes',measured='bitwise equal',tolerance=0))
 for key,prior in old.data.arrays.items():
  if key in regenerated.arrays:
   actual=regenerated.arrays[key];np.testing.assert_array_equal(actual,prior)
   exact.append(dict(check='Regenerated experiment array '+key,expected='archived array',measured='exactly equal',tolerance=0))
 fresh=replace(old,data=regenerated,shared_phase_result=None,eye_timing_result=None,amplitude_result=None)
 new_sp=refine_shared_phase(fresh,old.shared_phase_settings);assert asdict(new_sp)==asdict(sp)
 fresh=replace(fresh,shared_phase_result=new_sp);new_timing=compute_eye_timing(fresh);assert asdict(new_timing)==asdict(timing)
 exact.append(dict(check='Regenerated reference Tasks 1 and 2',expected='archived reanalysis',measured='exactly equal',tolerance=0))
 report=dict(status='passed',archived_configuration=str(args.source/'gui_config.json'),exact_checks=exact,tolerance_checks=tolerant,reference_baseline_replaced=False)
 (args.output/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
