"""Migration inventory, independent release backup, and byte-verified project copy."""
import argparse,hashlib,json,os,shutil,subprocess,sys,zipfile
from pathlib import Path

OLD=Path(r'C:\Users\henry\OneDrive\Documents\ChatGPT\dual_tail_characterization')
NEW=Path(r'C:\dev\codex\dual_tail_characterization')
BACKUP=Path(r'C:\Users\henry\Backups\dual_tail_characterization\validated-2026-11-28')
EVIDENCE=Path(__file__).with_name('migration_evidence')
RELEASE=Path('validation_releases/2026-11-28')
TAG='validated-2026-11-28'

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def save(name,value):
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    (EVIDENCE/name).write_text(json.dumps(value,indent=2),encoding='utf-8')

def git(*args):
    return subprocess.check_output(['git','-C',str(OLD),*args],env=dict(os.environ,GIT_OPTIONAL_LOCKS='0')).decode()

def excluded(name):
    return (name in {'.venv','clean_env','__pycache__','.validation_preview','build','run_io_tmp'}
            or name.startswith('.pytest') or name.startswith('clean_pytest_tmp') or name=='pytest_tmp')

def inventory():
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    for name,args in [('git_status.txt',('status','--porcelain=v2','--branch','--untracked-files=all')),
                      ('git_worktrees.txt',('worktree','list','--porcelain')),
                      ('git_config.txt',('config','--local','--list'))]:
        (EVIDENCE/name).write_text(git(*args),encoding='utf-8')
    for name,args in [('working_tree.patch',('diff','--binary')),('staged.patch',('diff','--cached','--binary'))]:
        (EVIDENCE/name).write_bytes(subprocess.check_output(['git','-C',str(OLD),*args]))
    tag=git('rev-parse',TAG+'^{}').strip()
    assert tag=='0247f0145c2a5a75843885ac5ceedc64b3dda8e0',tag
    assert (OLD/'.git').is_dir() and not (OLD/'.git').is_junction()
    assert not (OLD/'.git/objects/info/alternates').exists(),'External Git object dependency'
    assert git('worktree','list','--porcelain').count('worktree ')==1,'Linked worktrees require review'
    files=[];skipped=[];links=[];hydrated=0
    for current,dirs,names in os.walk(OLD):
        base=Path(current)
        for name in list(dirs):
            p=base/name
            if excluded(name):dirs.remove(name);skipped.append(p.relative_to(OLD).as_posix())
            elif p.is_symlink() or p.is_junction():
                dirs.remove(name);links.append(dict(path=str(p),target=str(p.resolve())))
        for name in names:
            p=base/name
            if p.is_symlink():links.append(dict(path=str(p),target=str(p.resolve())));continue
            if name.endswith(('.pyc','.pyo')):continue
            initial=p.stat();digest=sha(p);final=p.stat()
            assert initial.st_size==final.st_size and initial.st_mtime_ns==final.st_mtime_ns,('Changed during inventory',str(p))
            attrs=getattr(final,'st_file_attributes',0)
            assert not attrs&0x1000,('File remains offline after full read',str(p))
            hydrated+=bool(getattr(initial,'st_file_attributes',0)&(0x1000|0x400000|0x40000))
            files.append(dict(path=p.relative_to(OLD).as_posix(),bytes=final.st_size,sha256=digest))
            if len(files)%1000==0:print('Inventoried',len(files),'files',flush=True)
    assert not links,('External or linked files require review',links)
    total=sum(x['bytes'] for x in files);free=shutil.disk_usage(OLD.anchor).free
    backup_bytes=sum((OLD/RELEASE/n).stat().st_size for n in ['validated-2026-11-28.zip','validated_release.bundle'])
    required=total+backup_bytes+5*1024**3
    assert free>required,('Insufficient migration space',free,required)
    save('inventory.json',dict(old=str(OLD),new=str(NEW),backup=str(BACKUP),tag=TAG,commit=tag,
        head=git('rev-parse','HEAD').strip(),files=files,excluded_directories=skipped,links=links,
        source_bytes=total,free_bytes=free,required_bytes_with_environment_margin=required,
        initially_offline_or_recall_files_read_fully=hydrated,local_read_verified=True,
        git_index_sha256=sha(OLD/'.git/index')))
    print('Inventory passed:',len(files),'files;',total,'bytes; free',free,flush=True)

def backup():
    assert (EVIDENCE/'inventory.json').exists()
    BACKUP.mkdir(parents=True,exist_ok=True)
    names=['validated-2026-11-28.zip','validated_release.bundle','archive_sha256.txt','release_identity.json',
           'CONSOLIDATED_REPORT.md','runtime-requirements.txt','build-requirements.txt']
    for name in names:
        a=OLD/RELEASE/name;b=BACKUP/name
        if b.exists():assert sha(a)==sha(b),('Existing different backup',str(b))
        else:shutil.copy2(a,b)
        assert sha(a)==sha(b),name
        print('Backed up',name,flush=True)
    shutil.copy2(OLD/'scripts/verify_validated_release.py',BACKUP/'verify_validated_release.py')
    with zipfile.ZipFile(BACKUP/'validated-2026-11-28.zip') as z:
        (BACKUP/'SHA256SUMS.json').write_bytes(z.read('SHA256SUMS.json'))
    subprocess.run([sys.executable,str(BACKUP/'verify_validated_release.py'),'--archive',str(BACKUP/'validated-2026-11-28.zip')],check=True)
    subprocess.run(['git','bundle','verify',str(BACKUP/'validated_release.bundle')],cwd=OLD,check=True)
    save('backup.json',dict(status='passed',path=str(BACKUP),archive_sha256=sha(BACKUP/'validated-2026-11-28.zip'),
        independent_of_OneDrive=True,same_physical_disk=True,all_archive_members_verified=True))

def copy():
    data=json.loads((EVIDENCE/'inventory.json').read_text());assert json.loads((EVIDENCE/'backup.json').read_text())['status']=='passed'
    assert str(NEW)==r'C:\dev\codex\dual_tail_characterization'
    assert not NEW.exists(),'Destination already exists; do not merge over it'
    NEW.mkdir(parents=True)
    for i,row in enumerate(data['files'],1):
        a=OLD/row['path'];b=NEW/row['path'];b.parent.mkdir(parents=True,exist_ok=True)
        assert a.stat().st_size==row['bytes'] and sha(a)==row['sha256'],('Source changed before copy',row['path'])
        shutil.copy2(a,b)
        assert b.stat().st_size==row['bytes'] and sha(b)==row['sha256'],('Copy mismatch',row['path'])
        if i%1000==0:print('Copied and verified',i,'files',flush=True)
    actual={p.relative_to(NEW).as_posix() for p in NEW.rglob('*') if p.is_file()}
    assert actual=={r['path'] for r in data['files']},'Copied file count mismatch'
    assert sha(NEW/'.git/index')==data['git_index_sha256']
    assert subprocess.check_output(['git','-C',str(NEW),'rev-parse',TAG+'^{}']).decode().strip()==data['commit']
    save('copy_verification.json',dict(status='passed',source_count=len(data['files']),destination_count=len(actual),
        all_preserved_files_hash_exact=True,git_index_exact=True,tag_commit=data['commit'],excluded=data['excluded_directories']))
    destination=NEW/'migration/2026-11-28';destination.mkdir(parents=True)
    for p in EVIDENCE.iterdir():
        if p.is_file():shutil.copy2(p,destination/p.name)
    shutil.copy2(__file__,destination/'migrate_project.py')
    print('Complete copy and hash verification passed',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('phase',choices=['inventory','backup','copy']);args=p.parse_args()
    globals()[args.phase]()
