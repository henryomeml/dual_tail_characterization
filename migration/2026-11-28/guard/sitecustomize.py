"""Migration verification: reject Python filesystem access to the old project."""
import atexit,json,os,sys,time
OLD=os.path.normcase(r'C:\Users\henry\OneDrive\Documents\ChatGPT\dual_tail_characterization')
ROOT=r'C:\dev\codex\dual_tail_characterization'
blocked=[];counts={};enabled=True

def under_old(value):
    if not isinstance(value,(str,bytes,os.PathLike)):return False
    path=os.path.normcase(os.path.abspath(os.fsdecode(value)))
    return path==OLD or path.startswith(OLD+os.sep)

def check(event,args):
    if not enabled:return
    if event in ('open','os.listdir','os.scandir','os.chdir') and args and under_old(args[0]):
        blocked.append(dict(event=event,path=os.fsdecode(args[0])))
        raise PermissionError('Migration guard blocked original project access: '+os.fsdecode(args[0]))
    if event in ('open','os.listdir','os.scandir'):counts[event]=counts.get(event,0)+1

def finish():
    global enabled
    enabled=False
    name='guard_self_test' if os.environ.get('PAM_MIGRATION_GUARD_SELF_TEST')=='1' else 'audit_logs'
    folder=os.path.join(ROOT,'migration','2026-11-28',name);os.makedirs(folder,exist_ok=True)
    with open(os.path.join(folder,str(os.getpid())+'-'+str(time.time_ns())+'.json'),'w') as f:
        json.dump(dict(executable=sys.executable,cwd=os.getcwd(),argv=sys.argv,blocked=blocked,
                       operations=counts,sys_path=sys.path,guard='Python audit-hook filesystem deny for original project'),f,indent=2)

assert not any(under_old(p) for p in sys.path),'Original project on import path'
assert not under_old(os.getcwd()),'Original project is current directory'
sys.addaudithook(check);atexit.register(finish)
