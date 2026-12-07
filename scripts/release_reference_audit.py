"""Compare regenerated validation outputs with accepted references, without rewriting them."""
import argparse,csv,json,math,hashlib
from pathlib import Path


def main():
 p=argparse.ArgumentParser();p.add_argument('--release',type=Path,default=Path('validation_releases/2026-11-28'));args=p.parse_args();base=args.release.resolve();out=base/'results';checks=[];failures=[]
 specs=[('EH_stress','runs/eh_stress_study/all_estimates.csv','eh_stress/all_estimates.csv'),('EW_direct','runs/ew_validation/all_estimates.csv','ew/all_estimates.csv'),('EW_uniform','runs/ew_waveform_stress/boundary_estimates.csv','ew_uniform/boundary_estimates.csv'),('EW_beta22','runs/ew_waveform_stress_beta22/boundary_estimates.csv','ew_beta22/boundary_estimates.csv'),('Task1','runs/shared_phase_validation/validation_summary.csv','task1/validation_summary.csv'),('Task2','runs/eye_timing_validation/validation_summary.csv','task2/validation_summary.csv')]
 for name,old,new in specs:
  a=list(csv.DictReader(Path(old).open(encoding='utf-8')));b=list(csv.DictReader((out/new).open(encoding='utf-8')))
  extra_exact_rows=0
  if name=='EW_uniform' and a and 'data_source' not in a[0]:
   extra_exact_rows=sum(r.get('data_source')=='exact_continuous' for r in b)
   a=[dict(r,data_source='interpolated') for r in a]
   b=[r for r in b if r.get('data_source','interpolated')=='interpolated']
  if len(a)!=len(b):failures.append(dict(case=name,reason='row count mismatch',expected=len(a),measured=len(b)));continue
  numeric=0;exact=0;max_error=0.;mismatch=[]
  for i,(x,y) in enumerate(zip(a,b)):
   for k in x.keys()&y.keys():
    if (k.endswith('status') or k in ('seed','eye_id','estimate_type','estimator','data_source','case')) and x[k]!=y[k]:
     failures.append(dict(case=name,row=i,field=k,expected=x[k],measured=y[k],reason='semantic/status mismatch'))
    try:av,bv=float(x[k]),float(y[k])
    except (ValueError,TypeError):continue
    if not math.isfinite(av) or not math.isfinite(bv):continue
    numeric+=1;exact+=av==bv;error=abs(av-bv);max_error=max(max_error,error)
    if not math.isclose(av,bv,rel_tol=1e-12,abs_tol=1e-12):mismatch.append(dict(row=i,field=k,expected=av,measured=bv,signed_error=bv-av,absolute_tolerance=1e-12,relative_tolerance=1e-12))
  checks.append(dict(case=name,expected_source=old,measured_source=str(out/new),numeric_values=numeric,exact_matches=exact,additional_exact_continuous_rows=extra_exact_rows,maximum_absolute_difference=max_error,absolute_tolerance=1e-12,relative_tolerance=1e-12,passed=not mismatch))
  failures.extend(dict(case=name,**r) for r in mismatch)
 old=json.loads(Path('runs/claim16_vec_v2/separated/amplitude_analysis.json').read_text());new=json.loads((out/'vec/amplitude_analysis.json').read_text())
 for a,b in zip(old['eyes'],new['eyes']):
  for key in ('EH','mean_spacing','amplitude_Q','pair_SNR','pair_SNR_dB','tail_based_VEC_dB','lower_sample_count','upper_sample_count'):
   assert a[key]==b[key],(key,a[key],b[key])
 checks.append(dict(case='Task3_current_VEC_reference',expected_source='runs/claim16_vec_v2/separated/amplitude_analysis.json',measured_source=str(out/'vec/amplitude_analysis.json'),passed=True,comparison='all selected core per-eye values exactly equal'))
 # Every protected meaningful starting file must remain byte-identical except listed code corrections.
 allowed={'src/dual_tail_characterization/gui.py','src/dual_tail_characterization/run_controller.py','src/dual_tail_characterization/experiment_export.py','docs/gui.md','scripts/dual_tail_overlay_validation.py'}
 manifest=json.loads((base/'pre_correction_manifest.json').read_text())['files'];changed=[]
 for row in manifest:
  path=Path(row['path'])
  with path.open('rb') as stream:actual=hashlib.file_digest(stream,'sha256').hexdigest()
  if actual!=row['sha256']:
   changed.append(row['path'])
   if row['path'] not in allowed and not row['path'].startswith('src/dual_tail_characterization.egg-info/'):failures.append(dict(case='starting_state_integrity',reason='unexpected changed original file',file=row['path']))
 result=dict(checks=checks,failures=failures,changed_original_files=changed,accepted_reference_files_unchanged=not any(r.get('case')=='starting_state_integrity' for r in failures),baseline_replaced=False)
 (base/'reference_audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2));assert not failures,'Reference comparisons failed; inspect reference_audit.json'


if __name__=='__main__':main()
