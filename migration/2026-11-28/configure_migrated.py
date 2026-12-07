"""Apply only local workspace/path changes after a verified project copy."""
import hashlib,json,subprocess,sys,struct,shutil
from pathlib import Path

ROOT=Path(r'C:\dev\codex\dual_tail_characterization')
OUT=ROOT/'migration/2026-11-28'
OLD=r'C:\Users\henry\OneDrive\Documents\ChatGPT\dual_tail_characterization'

def main():
    assert json.loads((OUT/'copy_verification.json').read_text())['status']=='passed'
    before=subprocess.check_output(['git','rev-parse','validated-2026-11-28^{}'],cwd=ROOT).decode().strip()
    subprocess.run(['git','switch','-c','codex/migrate-local-2026-11-28'],cwd=ROOT,check=True)
    changes=[]
    def write(rel,text):
        p=ROOT/rel;prior=p.read_bytes() if p.exists() else None;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(text,encoding='utf-8')
        changes.append(dict(path=rel,before_sha256=hashlib.sha256(prior).hexdigest() if prior else None,
                            after_sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    settings=json.loads((ROOT/'.vscode/settings.json').read_text());settings.pop('python-envs.defaultEnvManager',None)
    settings.update({'python.defaultInterpreterPath':'${workspaceFolder}/.venv/Scripts/python.exe',
                     'python.terminal.activateEnvironment':True,'terminal.integrated.cwd':'${workspaceFolder}',
                     'chatgpt.openOnStartup':True})
    write('.vscode/settings.json',json.dumps(settings,indent=2)+'\n')
    write('.vscode/launch.json',json.dumps(dict(version='0.2.0',configurations=[dict(name='PAM GUI (local source)',type='debugpy',request='launch',module='dual_tail_characterization.gui',python='${workspaceFolder}/.venv/Scripts/python.exe',cwd='${workspaceFolder}',console='integratedTerminal')]),indent=2)+'\n')
    write('.vscode/tasks.json',json.dumps(dict(version='2.0.0',tasks=[dict(label='PAM: regression tests',type='process',command='${workspaceFolder}/.venv/Scripts/python.exe',args=['-m','pytest','-q','-o','addopts=','--basetemp=migration/2026-11-28/pytest_tmp'],options=dict(cwd='${workspaceFolder}'),problemMatcher=[])]),indent=2)+'\n')
    write('dual_tail_characterization.code-workspace',json.dumps(dict(folders=[dict(path='.')]),indent=2)+'\n')
    write('README.md',(ROOT/'README.md').read_text().replace(OLD,str(ROOT)))
    source=ROOT/'validation_releases/2026-11-28/results/workflow/generated/run_20261128_140813_73e941d1/gui_config.json'
    active=json.loads(source.read_text());original_output=active['output_root'];active['output_root']='runs/gui'
    write('migration/2026-11-28/configurations/separated_centers.json',json.dumps(active,indent=2)+'\n')
    assert subprocess.check_output(['git','rev-parse','validated-2026-11-28^{}'],cwd=ROOT).decode().strip()==before
    (OUT/'path_changes.json').write_text(json.dumps(dict(branch='codex/migrate-local-2026-11-28',
        tag_unchanged=before,changes=changes,original_archived_output_root=original_output,
        active_output_root='runs/gui',historical_reports_and_archives_unchanged=True),indent=2))
    print('Local path settings configured; validated tag unchanged',flush=True)
    for name in ('configure_migrated.py','migration_verify_release.py','migration_archived_gui.py','run_migration_checks.py','finalize_migration_report.py'):
        shutil.copy2(Path(__file__).with_name(name),OUT/name)
    (OUT/'guard').mkdir(exist_ok=True)
    shutil.copy2(Path(__file__).with_name('sitecustomize.py'),OUT/'guard/sitecustomize.py')
    assert sys.version_info[:3]==(3,13,2) and struct.calcsize('P')*8==64
    assert not (ROOT/'.venv').exists(),'Never reuse a relocated virtual environment'
    subprocess.run([sys.executable,'-m','venv',str(ROOT/'.venv')],cwd=ROOT,check=True)
    py=str(ROOT/'.venv/Scripts/python.exe');wheels='validation_releases/2026-11-28/wheelhouse'
    steps=[('install_dependencies',[py,'-m','pip','install','--no-index','--find-links',wheels,
            '-r','validation_releases/2026-11-28/runtime-requirements.txt','-r','validation_releases/2026-11-28/build-requirements.txt']),
           ('install_editable',[py,'-m','pip','install','--no-index','--no-build-isolation','--no-deps','-e','.'])]
    for name,cmd in steps:
        print('START',name,flush=True)
        with (OUT/(name+'.log')).open('w',encoding='utf-8') as log:
            subprocess.run(cmd,cwd=ROOT,check=True,stdout=log,stderr=subprocess.STDOUT)
        print('PASSED',name,flush=True)
    packages=json.loads(subprocess.check_output([py,'-m','pip','list','--format=json'],cwd=ROOT))
    (OUT/'environment.json').write_text(json.dumps(dict(python=sys.version,architecture_bits=64,
        base_python=sys.executable,venv_python=py,packages=packages,offline_install=True,
        package_mode='editable source checkout'),indent=2))
    print('Fresh offline editable environment ready',flush=True)

def repair_editor():
    p=ROOT/'.vscode/settings.json';settings=json.loads(p.read_text())
    settings['python.defaultInterpreterPath']=str(ROOT/'.venv/Scripts/python.exe')
    settings['python.useEnvironmentsExtension']=False
    settings['chat.disableAIFeatures']=True
    settings['python.analysis.include']=['src','scripts','tests','benchmarks']
    settings['python.analysis.exclude']=['**/.venv/**','**/runs/**','**/drawings/**','**/validation_releases/**','**/migration/**']
    settings['files.watcherExclude']={**settings.get('files.watcherExclude',{}),**{pattern:True for pattern in ['**/runs/**','**/drawings/**','**/validation_releases/**','**/migration/**']}}
    prior=p.read_bytes();(OUT/'settings_before_editor_repair.json').write_bytes(prior)
    p.write_text(json.dumps(settings,indent=2)+'\n')
    workspace=ROOT/'dual_tail_characterization.code-workspace'
    workspace_data=json.loads(workspace.read_text());workspace_data['settings']=settings
    workspace.write_text(json.dumps(workspace_data,indent=2)+'\n')
    record=json.loads((OUT/'path_changes.json').read_text())
    for row in record['changes']:
        if row['path']=='.vscode/settings.json':row['after_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
        if row['path']=='dual_tail_characterization.code-workspace':row['after_sha256']=hashlib.sha256(workspace.read_bytes()).hexdigest()
    record['editor_startup_corrections']=dict(reason='Python-environment configure request and Codex renderer both timed out during initial extension startup; Pylance reported excessive source-file indexing; DevTools attributed 83.49 percent of a sampled ten-second extension-host interval to github.copilot-chat',explicit_interpreter=str(ROOT/'.venv/Scripts/python.exe'),saved_data_removed_from_watcher_and_analysis_only=True,workspace_level_settings_for_window_scoped_keys=True,preview_environments_extension_disabled_for_this_workspace_only=True,builtin_Copilot_disabled_for_this_workspace_only=True)
    exclude=ROOT/'.git/info/exclude'
    lines='\n# Disposable migration verification caches\nmigration/2026-11-28/pytest_tmp/\nmigration/2026-11-28/mpl_cache/\n'
    if lines not in exclude.read_text():
        before=exclude.read_bytes();exclude.write_text(exclude.read_text()+lines)
        record['changes'].append(dict(path='.git/info/exclude',before_sha256=hashlib.sha256(before).hexdigest(),after_sha256=hashlib.sha256(exclude.read_bytes()).hexdigest(),purpose='Ignore disposable caches only; preserve visibility of meaningful untracked files'))
    (OUT/'path_changes.json').write_text(json.dumps(record,indent=2))
    shutil.copy2(__file__,OUT/'configure_migrated.py')
    print('Editor-only startup/path repairs applied; no application code changed',flush=True)

if __name__=='__main__':
    if '--editor-repair' in sys.argv:repair_editor()
    else:main()
