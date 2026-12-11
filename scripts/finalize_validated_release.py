"""Finalize a validated release with an isolated Git index and content-hashed archive."""
import argparse,csv,hashlib,json,os,shutil,subprocess,sys,zipfile
from pathlib import Path
import xml.etree.ElementTree as ET


def digest(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
 p=argparse.ArgumentParser();p.add_argument('--release',type=Path,default=Path('validation_releases/2026-11-28'));p.add_argument('--tag',default='validated-2026-11-28');p.add_argument('--prepare-only',action='store_true');args=p.parse_args();root=Path.cwd();base=args.release.resolve();out=base/'results'
 def read(path):return json.loads(path.read_text(encoding='utf-8'))
 executions=read(base/'case_execution.json');latest={r['name']:r for r in executions}
 assert len(latest)==16 and all(r['status']=='passed' for r in latest.values()),'Complete all established cases first'
 workflow=read(out/'workflow/verification.json');assert workflow['status']=='passed'
 repro=read(out/'reproducibility/verification.json');assert repro['status']=='passed'
 audit=read(base/'reference_audit.json');assert not audit['failures']
 testdoc=ET.parse(base/'clean_pytest.xml');suites=list(testdoc.getroot().iter('testsuite'));testcount=sum(int(s.get('tests',0)) for s in suites)
 assert testcount>=394 and all(int(s.get('errors',0))==int(s.get('failures',0))==0 for s in suites),'Final clean-environment tests must pass'
 assert digest(root/'.git/index')==digest(base/'original_git_index'),'Original Git staging index changed'
 application_wheels=list((base/'wheelhouse').glob('dual_tail_characterization-*.whl'));assert len(application_wheels)==1
 with zipfile.ZipFile(application_wheels[0]) as wheel:
  for name in wheel.namelist():
   if name.startswith('dual_tail_characterization/') and name.endswith('.py'):assert wheel.read(name)==(Path('src')/name).read_bytes(),name
 source_paths=[Path(x) for x in subprocess.check_output(['git','ls-files','-z','--cached','--others','--exclude-standard','--','src','scripts','tests','docs','benchmarks','pyproject.toml','README.md','run_gui.bat','.gitignore']).decode().split('\0') if x]
 source_paths=[p for p in source_paths if p.is_file() and '__pycache__' not in p.parts and not any(x.endswith('.egg-info') for x in p.parts)]
 source_manifest={p.as_posix():digest(p) for p in sorted(set(source_paths))}
 (base/'validated_source_manifest.json').write_text(json.dumps(source_manifest,indent=2),encoding='utf-8')
 source_hash=hashlib.sha256(json.dumps(source_manifest,sort_keys=True).encode()).hexdigest()
 parent=read(base/'git_head.json')['head'];case_table='\n'.join(f"| {r['name']} | passed | {r['elapsed_seconds']:.1f} s | logs/{r['name']}.log |" for r in latest.values())
 lines=['# Consolidated validation report - 2026-11-28','',f'Starting commit: `{parent}`. Validated source content hash: `{source_hash}`. Tag: `{args.tag}`.',
 '', '## Starting state and preservation','', 'No AGENTS.md was found in the repository or its ancestors. The starting worktree had staged, unstaged and untracked work. The 3,882-file pre-correction snapshot, Git bundle, separate staged/unstaged binary patches, original Git index and complete dependency inventory were preserved before corrections. The normal working branch and staging index remain untouched by release creation.',
 '', '## Established cases','', '| Case | Result | Duration | Evidence |','|---|---|---|---|',case_table,
 '', 'The initial regression suite passed 389 tests. The final isolated offline-installed environment passed '+str(testcount)+' tests, including the new persisted-run checks. Original test tolerances, reference values, stress supports, seeds, mixture K and waveform parameters were not relaxed.',
 '', '## Corrections and failure investigation','', 'The workflow inspection found that Load run inputs only restored an in-memory input snapshot. A real File > Open saved run command was added. It restores exact saved samples, plotting settings, cached EH/EW and Tasks 1-3; validates both historical embedded-snapshot key spellings, configurations and analysis signatures and new exported-file hashes; retains typed validation tables; makes arrays read-only; and defaults re-export to a separate directory. The first real GUI round trip exposed JSON lists being restored where EW crossing records require candidate-time tuples (11,994 schema differences, with identical numerical values). The importer now restores that declared tuple field; an added regression test preserves the strict result-equality check. The failed log and field diagnosis are retained. Duplicate open run IDs are rejected instead of overwritten. Legacy exports without typed-table/integrity files retain their historical limitations explicitly. Historical VEC conventions are not guessed or silently relabeled.',
 '', 'Corrections are limited to run_io.py, GUI/controller wiring, extra persistence/integrity exports, tests, validation/reproduction/release scripts and GUI documentation. The overlay validation summary also now records the actual distinct grayscale/schematic sheet sizes, correcting an obsolete shared-size description without changing drawing geometry. No estimator equations or accepted numerical baseline were replaced. Initial offline dependency retrieval failed in the sandbox; the authorized download succeeded and the release preserves the wheels. Build tools are separately pinned, and runtime dependency versions match the validated environment.',
 '', 'A second workflow check found only display_projection.view differed between schematic and density exports; every numerical field was identical. Both views are now exercised before restoring the same view for the strict export comparison. The second failure log and field-level diagnosis are preserved. This corrects the comparison setup without changing application results or weakening numerical equality.',
 '', '## Expected, measured and tolerance comparisons','', '| Case | Numeric comparisons | Exact values | Maximum absolute difference | Tolerance |','|---|---:|---:|---:|',]
 for r in audit['checks']:
  lines.append(f"| {r['case']} | {r.get('numeric_values','core eye metrics')} | {r.get('exact_matches','all selected')} | {r.get('maximum_absolute_difference',0):.6g} | "+('exact' if 'numeric_values' not in r else 'abs 1e-12, rel 1e-12')+' |')
 lines+=['', '### Changed paths for this validation release','']
 for path in ['src/dual_tail_characterization/run_io.py','src/dual_tail_characterization/run_controller.py','src/dual_tail_characterization/gui.py','src/dual_tail_characterization/experiment_export.py','docs/gui.md','tests/test_run_io.py','scripts/release_validation.py','scripts/release_workflow_gui.py','scripts/release_reproducibility.py','scripts/release_reference_audit.py','scripts/finalize_validated_release.py','scripts/verify_validated_release.py','scripts/dual_tail_overlay_validation.py']:
  lines.append('- `'+path+'`')
 lines+=['', 'Detailed expected/measured values and unchanged-reference provenance are in reference_audit.json and the per-case JSON/CSV files. Each validation script retains its own analytical/statistical acceptance criteria; these were not changed. In particular, Task 2 continuous-connector timing comparisons use the established 1e-4 UI bound, the retained-eye residual identity uses 1e-13 UI, and the EW sampled-crossing prediction check uses 5e-12 UI. Those accuracy checks are separate from saved-result regression comparisons.',
 ]
 lines+=['', '### Clean deterministic EW: individual 1% boundaries','', '| Eye | Edge | Analytical reference UI | Empirical UI | Existing fitted UI | Empirical-reference UI | Fitted-reference UI |','|---|---|---:|---:|---:|---:|---:|']
 for r in csv.DictReader((out/'ew_analytical/ew_boundary_comparison.csv').open()):
  lines.append(f"| {r['eye_id']} | {r['edge']} | {float(r['reference_boundary_ui']):.9f} | {float(r['empirical_boundary_ui']):.9f} | {float(r['fitted_boundary_ui']):.9f} | {float(r['empirical_minus_reference_ui']):+.7g} | {float(r['fitted_minus_reference_ui']):+.7g} |")
 analytic=read(out/'ew_analytical/verification.json')
 lines+=['', 'Clean empirical sampling/interpolation error is distinct from pooled-fit modeling bias. The reference places atoms at configured connector crossings with observed class weights. Maximum residual after predicting the saved sampling/interpolation rule: '+format(analytic['max_residual_after_sampling_prediction_ui'],'.7g')+' UI (required <5e-12 UI). Fitted-boundary inaccuracy is retained as a measured limitation, not validated as an accurate estimator.']
 lines+=['', '### EW stress boundaries before width','', '| Law | Crossing source | Estimator | Quantity | Median absolute error UI | Maximum absolute error UI | Mean signed error UI |','|---|---|---|---|---:|---:|---:|']
 for law,folder in [('uniform','ew_uniform'),('Beta(2,2)','ew_beta22')]:
  for r in csv.DictReader((out/folder/'error_summary.csv').open()):
   lines.append(f"| {law} | {r.get('data_source','interpolated')} | {r['estimator']} | {r['metric']} | {float(r['median_absolute_error_ui']):.7g} | {float(r['maximum_absolute_error_ui']):.7g} | {float(r.get('mean_signed_error_ui') or 0):+.7g} |")
 lines+=['', 'The historical uniform archive contains only interpolated-crossing estimates. New exact-continuous rows are additional coverage, verified separately; shared interpolated rows remain the regression baseline. Both full stress tests use 107,000 symbols/seed, 128 samples/UI and seeds 0-9. References use the configured continuous connectors and recorded class weights. Point/uniform remains experimental; its performance under Beta stress is assessed against the Beta reference, not against a preferred estimator ranking. A fitted-model bias is a measured limitation, not grounds for moving the baseline or changing K. Exclusions, per-edge accepted counts and exact-versus-interpolated comparisons are preserved in each stress output.',
 ]
 lines+=['', '### Experimental class-aware robustness conclusion','', '| Law | Crossing source | Left: class-aware beats empirical | Right: class-aware beats empirical |','|---|---|---:|---:|']
 for law,folder in [('uniform','ew_uniform'),('Beta(2,2)','ew_beta22')]:
  comparisons=list(csv.DictReader((out/folder/'seed_comparisons.csv').open()))
  for source_name in sorted({r['data_source'] for r in comparisons}):
   rows=[r for r in comparisons if r['data_source']==source_name]
   wins=[sum(r['class_aware_better_than_empirical_'+edge].lower()=='true' for r in rows) for edge in ('ell','r')]
   lines.append(f"| {law} | {source_name} | {wins[0]} / {len(rows)} | {wins[1]} / {len(rows)} |")
 beta_summary=list(csv.DictReader((out/'ew_beta22/error_summary.csv').open()))
 for source_name in ('interpolated','exact_continuous'):
  selected={r['metric']:r for r in beta_summary if r['data_source']==source_name and r['estimator']=='experimental_class_aware'}
  left,right=[float(selected[k]['mean_signed_error_ui']) for k in ('ell','r')]
  direction='systematic inward shifts on both edges' if left>0 and right<0 else 'signed boundary shifts shown in the error table'
  lines.append(f'Beta {source_name}: class-aware mean signed errors are left {left:+.7g} UI and right {right:+.7g} UI: {direction}.')
 lines+=['', 'The Beta law preserves support and zero mean but changes both distribution shape and RMS (h/sqrt(5), versus h/sqrt(3) for uniform). The unchanged point/uniform model can therefore be systematically biased under Beta stress even though it works well for uniform stress. This is a robustness result for these specific laws, not a BER target or a reason to alter accepted references or fitted component counts.']
 lines+=['', '### Stress population counts','', '| Law | Seed | Left accepted / eligible | Right accepted / eligible | Excluded |','|---|---|---:|---:|---:|']
 for law,folder in [('uniform','ew_uniform'),('Beta(2,2)','ew_beta22')]:
  for r in csv.DictReader((out/folder/'counts_and_checks.csv').open()):
   lines.append(f"| {law} | {r['seed']} | {r['left_accepted']} / {r['left_eligible']} | {r['right_accepted']} / {r['right_eligible']} | {r['excluded']} |")
 lines+=['', '### Physical-quantity-dependent VEC','', '| Eye | Accepted expected dB | Measured dB | Absolute tolerance dB |','|---|---:|---:|---:|']
 for r in read(out/'reproducibility/verification.json')['tolerance_checks']:
  lines.append(f"| {r['check']} | {r['expected']:.12f} | {r['measured']:.12f} | {r['tolerance']:.1e} |")
 lines+=['', 'Electrical voltage with the declared common impedance uses factor 20. Explicit calibrated linear optical power uses factor 10, including proportional voltage representations. D/EH=2 gives 6.0205999133 dB and 3.0102999566 dB respectively; D/EH=1 gives zero. Missing/incompatible quantity metadata, nonfinite inputs and closed eyes retain explicit statuses. The separate optical formula fixture is illustrative, not acquired optical data.']
 lines+=['', '### Workflow and reproducibility','', 'The real Tk workflow generated the separated-center preset, analyzed EH/EW/Tasks 1-3, displayed the dual-tail schematic/density overlays, exported, reopened through the File command and re-exported into a separate folder. Saved waveform arrays and all five cached result groups match exactly. GUI values match JSON exactly; workbook numbers use absolute tolerance 1e-12. No GUI callback errors occurred.',
 '', 'The archived-waveform reanalysis reproduces Tasks 1 and 2 exactly and the unchanged Task 3 moments/EH/Q/SNR exactly. Regeneration from the saved configuration reproduces every saved waveform array bitwise and Tasks 1/2 exactly. Corrected voltage VEC is checked separately against the accepted Claim 16 values with 1e-12 dB tolerance. Historical unit-only snapshots remain unclassified rather than guessed. See results/reproducibility/verification.json for exact and tolerant rows separately.',
 '', '## Release and reproduction','', 'The annotated Git tag points to a new source-snapshot commit with the original HEAD as parent; it includes the existing uncommitted implementation as validated. The working branch and staging index are not moved. The separate ZIP includes current source, all original saved runs/drawings, new results and analytical references, configuration files, logs, pinned runtime/build wheels, source manifest, report and Git bundle. SHA256SUMS.json covers archived files. Python 3.13 x64 on Windows is required for the preserved binary wheels; the Python interpreter and Windows/Tk runtime are prerequisites, not bundled.',
 '', 'After extracting the archive at its repository root, run:', '', '```powershell', 'py -3.13 -m venv .venv', r'.\.venv\Scripts\python.exe -m pip install --no-index --find-links validation_releases/2026-11-28/wheelhouse -r validation_releases/2026-11-28/runtime-requirements.txt', r'.\.venv\Scripts\python.exe -m pip install --no-index --find-links validation_releases/2026-11-28/wheelhouse dual-tail-characterization==0.1.0', r'.\.venv\Scripts\python.exe -m pytest -q -o addopts= --basetemp=validation_releases/reproduction_tmp', r'.\.venv\Scripts\python.exe scripts/release_validation.py --output validation_releases/reproduction/results', r'.\.venv\Scripts\python.exe scripts/release_workflow_gui.py --output validation_releases/reproduction/results/workflow', r'.\.venv\Scripts\python.exe scripts/release_reproducibility.py --output validation_releases/reproduction/results/reproducibility', r'.\run_gui.bat', '```', '', 'To inspect source from the tag, fetch the preserved Git bundle into a clone and check out the annotated tag. New validation runs must use a new output directory rather than overwrite the accepted reference directories. Raw numerical histograms and boundary data remain separate from display normalization and rendering. Full application integration passed within the tested waveform/analysis/GUI/export workflow; no BER or standardized-compliance claim is made.']
 report='\n'.join(lines)+'\n';(base/'CONSOLIDATED_REPORT.md').write_text(report,encoding='utf-8')
 info=dict(tag=args.tag,parent_head=parent,source_content_sha256=source_hash,report_sha256=digest(base/'CONSOLIDATED_REPORT.md'),final_tests=testcount,reference_baseline_replaced=False)
 (base/'release_info.json').write_text(json.dumps(info,indent=2),encoding='utf-8')
 if args.prepare_only:
  print('Prepared consolidated report and source manifest; no Git refs changed');return
 env=dict(os.environ,GIT_INDEX_FILE=str(base/'release_git_index'))
 def git(*cmd,input=None):return subprocess.check_output(['git','-c','core.autocrlf=false','-c','core.safecrlf=false',*cmd],env=env,input=input,cwd=root).decode().strip()
 assert subprocess.run(['git','rev-parse','--verify','refs/tags/'+args.tag],capture_output=True).returncode!=0,'Tag already exists; never replace a validated tag'
 git('read-tree','HEAD')
 # Explicit file list excludes caches, local environments and large reference binaries from Git objects.
 git('add','--',*[str(p) for p in sorted(set(source_paths))])
 for name,path in [('VALIDATED_RELEASE.json',base/'release_info.json'),('validation_release/CONSOLIDATED_REPORT.md',base/'CONSOLIDATED_REPORT.md'),('validation_release/runtime-requirements.txt',base/'runtime-requirements.txt'),('validation_release/build-requirements.txt',base/'build-requirements.txt'),('validation_release/validated_source_manifest.json',base/'validated_source_manifest.json')]:
  blob=git('hash-object','-w',str(path));git('update-index','--add','--cacheinfo','100644',blob,name)
 tree=git('write-tree');message=f'Preserve validated release {args.tag}\n\n{testcount} tests; established EH/EW/Tasks 1-3, workflow and reproducibility checks passed.\nSource SHA256: {source_hash}\nOriginal working branch/index preserved.\n'
 commit=git('commit-tree',tree,'-p',parent,input=message.encode())
 tagmsg=base/'tag_message.txt';tagmsg.write_text(message+f'Validation report SHA256: {info["report_sha256"]}\n',encoding='utf-8')
 for path,expected in source_manifest.items():
  blob=subprocess.check_output(['git','cat-file','blob',commit+':'+path],cwd=root)
  assert hashlib.sha256(blob).hexdigest()==expected,('Git snapshot differs from validated source bytes',path)
 git('tag','-a',args.tag,commit,'-F',str(tagmsg))
 assert digest(root/'.git/index')==digest(base/'original_git_index')
 subprocess.run(['git','bundle','create',str(base/'validated_release.bundle'),'--all'],check=True)
 identity=dict(info,commit=commit,tag_object=git('rev-parse',args.tag));(base/'release_identity.json').write_text(json.dumps(identity,indent=2),encoding='utf-8')
 # Archive source and historical reference state alongside the complete new evidence.
 archive=base/f'{args.tag}.zip';manifest={}
 existing_refs=[Path(r['path']) for r in read(base/'pre_correction_manifest.json')['files'] if Path(r['path']).parts[0] in ('runs','drawings')]
 evidence=[]
 for pth in base.rglob('*'):
  if not pth.is_file():continue
  rel=pth.relative_to(base)
  if rel.parts[0] in ('clean_env','pytest_tmp','run_io_tmp','clean_pytest_tmp','clean_pytest_tmp_final','clean_pytest_tmp_release') or '__pycache__' in rel.parts:continue
  if pth.suffix=='.zip' or pth.name in ('original_git_index','release_git_index'):continue
  evidence.append(pth.relative_to(root))
 paths=sorted(set(source_paths+existing_refs+evidence))
 with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
  for rel in paths:
   path=root/rel
   manifest[rel.as_posix()]=digest(path);z.write(path,rel.as_posix())
  z.writestr('SHA256SUMS.json',json.dumps(manifest,indent=2))
 (base/'archive_sha256.txt').write_text(digest(archive)+'  '+archive.name+'\n')
 (base/'archive_inventory.json').write_text(json.dumps(dict(archive=str(archive),files=len(manifest),bytes=archive.stat().st_size,tag=args.tag,commit=commit),indent=2))
 print(json.dumps(dict(identity,archive=str(archive),archive_bytes=archive.stat().st_size),indent=2))


if __name__=='__main__':main()
