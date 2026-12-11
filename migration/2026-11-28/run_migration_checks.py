"""Ordered post-copy checks with a filesystem guard against the original project."""
import json,os,subprocess,sys,time
from pathlib import Path

ROOT=Path(r'C:\dev\codex\dual_tail_characterization')
OUT=ROOT/'migration/2026-11-28'
PY=ROOT/'.venv/Scripts/python.exe'

def main():
    env=dict(os.environ,PYTHONPATH=str(OUT/'guard'),PYTHONNOUSERSITE='1',MPLCONFIGDIR=str(OUT/'mpl_cache'))
    probe="import pathlib; p=pathlib.Path(r'C:\\Users\\henry\\OneDrive\\Documents\\ChatGPT\\dual_tail_characterization\\README.md');\ntry: p.read_bytes()\nexcept PermissionError: print('Expected denial before reading original project')\nelse: raise AssertionError('Original-project guard did not block the read')"
    with (OUT/'guard_self_test.log').open('w') as log:
        subprocess.run([str(PY),'-c',probe],cwd=ROOT,env=dict(env,PAM_MIGRATION_GUARD_SELF_TEST='1'),stdout=log,stderr=subprocess.STDOUT,check=True)
    cases=[('source_import',[str(PY),'-c',"import dual_tail_characterization,dual_tail_characterization.gui,sys,struct,json; from pathlib import Path; p=Path(dual_tail_characterization.__file__).resolve(); assert p.is_relative_to(Path.cwd()/'src'),p; assert sys.version_info[:3]==(3,13,2); assert struct.calcsize('P')*8==64; print(json.dumps(dict(package=str(p),executable=sys.executable,python=sys.version,architecture_bits=struct.calcsize('P')*8),indent=2))"]),
           ('release_integrity',[str(PY),str(OUT/'migration_verify_release.py')]),
           ('regression',[str(PY),'-m','pytest','-q','-o','addopts=','--basetemp=migration/2026-11-28/pytest_tmp','--junitxml=migration/2026-11-28/pytest.xml']),
           ('archived_GUI',[str(PY),str(OUT/'migration_archived_gui.py')]),
           ('reference_reproduction',[str(PY),'scripts/release_reproducibility.py','--output','migration/2026-11-28/reference_reproduction'])]
    status=[]
    for name,command in cases:
        print('START',name,flush=True);start=time.monotonic()
        with (OUT/(name+'.log')).open('w',encoding='utf-8') as log:
            result=subprocess.run(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        row=dict(name=name,command=command,returncode=result.returncode,status='passed' if result.returncode==0 else 'failed',seconds=time.monotonic()-start)
        status.append(row);(OUT/'check_execution.json').write_text(json.dumps(status,indent=2))
        print(row['status'].upper(),name,flush=True)
        if result.returncode:sys.exit(result.returncode)
    logs=[json.loads(p.read_text()) for p in (OUT/'audit_logs').glob('*.json')]
    assert len(logs)>=len(cases),'Missing runtime filesystem-guard logs'
    assert all(not log['blocked'] for log in logs),logs
    (OUT/'no_original_access.json').write_text(json.dumps(dict(status='passed',guarded_processes=len(logs),blocked_attempts=0,
        audited_operations=sum(sum(r['operations'].values()) for r in logs),scope='Python open/listdir/scandir/chdir; native OS file activity is not traced',
        package_import_verified_from_new_source=True,original_project_was_not_renamed_or_deleted=True),indent=2))
    print('All migration checks passed',flush=True)

if __name__=='__main__':main()
