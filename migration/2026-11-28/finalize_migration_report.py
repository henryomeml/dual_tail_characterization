"""Consolidate verified migration evidence without altering the release baseline."""
import hashlib,json,re,subprocess,xml.etree.ElementTree as ET
from pathlib import Path

ROOT=Path(r'C:\dev\codex\dual_tail_characterization')
OUT=ROOT/'migration/2026-11-28'

def sha(p):
    with p.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    read=lambda name:json.loads((OUT/name).read_text())
    inventory=read('inventory.json');copy=read('copy_verification.json');backup=read('backup.json')
    env=read('environment.json');paths=read('path_changes.json');checks=read('check_execution.json')
    integrity=read('release_integrity.json');gui=read('archived_gui_verification.json')
    repro=read('reference_reproduction/verification.json');audit=read('no_original_access.json')
    assert len(checks)==5 and all(c['status']=='passed' for c in checks)
    suites=list(ET.parse(OUT/'pytest.xml').iter('testsuite'))
    testcount=sum(int(s.get('tests',0)) for s in suites)
    assert testcount==394 and all(int(s.get('failures',0))+int(s.get('errors',0))==0 for s in suites)
    canonical=lambda s:re.sub(r'[-_.]+','-',s).lower()
    packages={canonical(r['name']):r['version'] for r in env['packages']}
    pinned=[]
    for filename in ['runtime-requirements.txt','build-requirements.txt']:
        for line in (ROOT/'validation_releases/2026-11-28'/filename).read_text().splitlines():
            if '==' in line:
                name,version=line.strip().split('==');assert packages[canonical(name)]==version,(name,version)
                pinned.append(dict(name=name,version=version))
    git=lambda *args:subprocess.check_output(['git',*args],cwd=ROOT).decode().strip()
    tag=git('rev-parse','validated-2026-11-28^{}');assert tag==inventory['commit']
    assert git('rev-parse','validated-2026-11-28')=='7dc7845ee2c7f709372ddf05f5b168c8f0b4010e'
    assert git('branch','--show-current')=='codex/migrate-local-2026-11-28'
    validated=json.loads((ROOT/'validation_releases/2026-11-28/validated_source_manifest.json').read_text())
    changed_source=[p for p,digest in validated.items() if sha(ROOT/p)!=digest]
    assert changed_source==['README.md'],changed_source
    refs=[r for r in inventory['files'] if r['path'].startswith(('runs/','drawings/','validation_releases/'))]
    for i,row in enumerate(refs,1):
        assert sha(ROOT/row['path'])==row['sha256'],('Preserved reference changed',row['path'])
        if i%1000==0:print('Rechecked',i,'preserved reference/evidence files',flush=True)
    selftests=[json.loads(p.read_text()) for p in (OUT/'guard_self_test').glob('*.json')]
    assert selftests and all(len(r['blocked'])==1 for r in selftests),'Guard self-test evidence missing'
    status=git('status','--porcelain=v2','--branch','--untracked-files=all')
    (OUT/'git_status_after.txt').write_text(status)
    summary=dict(status='passed_pending_user_acceptance',old_path=inventory['old'],new_path=str(ROOT),backup=backup,
        copied_files=copy['destination_count'],copied_hashes_exact=True,preserved_reference_files_rechecked=len(refs),
        release_commit=tag,tag_object_unchanged=True,branch='codex/migrate-local-2026-11-28',tests=testcount,
        all_validation_steps_passed=True,dependency_pins_verified=pinned,original_deleted=False,
        path_changes=paths['changes'],Python_filesystem_guard=audit)
    (OUT/'migration_verification.json').write_text(json.dumps(summary,indent=2))
    rows='\n'.join(f"| {c['name']} | passed | {c['seconds']:.1f} s | {c['name']}.log |" for c in checks)
    modifications='\n'.join('- `'+r['path']+'`' for r in paths['changes'])
    versions='\n'.join('| '+r['name']+' | '+r['version']+' |' for r in pinned)
    lines=[
      '# Migration verification — 2026-11-28','',
      '**Status: verified; original OneDrive folder retained pending user acceptance.**','',
      f"Old: `{inventory['old']}`  ",f'New: `{ROOT}`  ',f"Independent backup: `{backup['path']}`",'',
      f"Validated tag: `validated-2026-11-28` → `{tag}`. The annotated tag object is unchanged. Development branch: `codex/migrate-local-2026-11-28`.",
      'The new branch was created from the copied working branch, retaining its staged, unstaged and untracked implementation. It was not reset to the tag; the tag remains the immutable validated snapshot. Nothing was pushed.',
      '', '## Preservation and copy', '',
      f"The supplied ZIP verifier passed on the original, independent backup and migrated release: {integrity['verified_files']:,} member hashes, plus the complete archive SHA256 `{integrity['archive_sha256']}`. `SHA256SUMS.json` is at the root inside the ZIP, and is also extracted in the backup folder. The Git bundle passed `git bundle verify`.",
      f"All {copy['destination_count']:,} preserved project files ({inventory['source_bytes']:,} bytes) were copied with matching SHA256 hashes and file counts, including `.git`, hidden project files, configurations, reference arrays, runs, drawings, release archives and dependency wheels. The copied staging index initially matched byte for byte. Before copying, every preserved source file was read completely; none remained marked offline. No symlink/junction dependencies or external Git object store were found, and there was one Git worktree.",
      f"Free space before copying: {inventory['free_bytes']/1024**3:.2f} GiB; calculated copy + backup + environment allowance: {inventory['required_bytes_with_environment_margin']/1024**3:.2f} GiB. Old `.venv`, the release test environment, build products and disposable pytest/Python caches were excluded; their exact paths are in `copy_verification.json`.",
      f"After all new checks, {len(refs):,} copied historical reference/release-evidence files were rehashed and remain unchanged. The release ZIP and historical reports were not rewritten. The integrity verifier's report was redirected to `release_integrity.json`, retaining all original verification assertions.",
      'The backup is outside OneDrive but on the same physical C: disk. The removable D: drive reported no capacity. A second physical/offsite copy remains advisable; this copy protects against synced-folder deletion, not disk failure.',
      '', '## Recreated environment and active paths', '',
      'A fresh isolated `.venv` was created with Python **3.13.2 x64**, the exact validated interpreter version and architecture. Runtime and build dependencies were installed offline from preserved wheels. The application was installed with `--no-build-isolation --no-deps -e .`, so normal imports resolve to the new `src/dual_tail_characterization` checkout. No relocated environment was reused.',
      'Path-only changes, recorded individually in `path_changes.json`:',modifications,
      'The existing GUI launcher already changes directory to its own folder. GUI preset outputs remain relative (`runs/gui`), which resolves inside the new checkout. The separately saved active separated-centers configuration uses `runs/gui`; historical snapshots retain their original absolute paths as provenance. When using a historical snapshot for a new generation, select a new output root or load the separate active configuration.',
      'VS Code workspace settings select `${workspaceFolder}/.venv/Scripts/python.exe`; launch/task working directories use `${workspaceFolder}`. Codex is configured to open its sidebar on startup. See `workspace_opening.json` for the observed editor state.',
      '', '## Verification results', '', '| Check | Result | Duration | Evidence |','|---|---|---|',rows,
      f"Regression suite: **{testcount} passed**, zero failures/errors. The archived-run GUI displayed both overlays, kept waveform samples and all five analysis groups exact, and exported under `{gui['export']}`. GUI values agree with JSON exactly; workbook values use absolute tolerance 1e-12.",
      f"Archived-waveform reanalysis and saved-configuration regeneration passed. The reproducibility report separates {len(repro['exact_checks'])} exact/bitwise checks from {len(repro['tolerance_checks'])} VEC comparisons at 1e-12 dB. No accepted reference value or tolerance was changed.",
      f"The source-import check and all verification commands ran with an inherited Python filesystem audit guard that rejects access under the old project. The guard self-test rejected a deliberate old-folder read before data access. Actual workloads recorded zero blocked attempts over {audit['guarded_processes']} processes and {audit['audited_operations']:,} audited filesystem operations. Fresh environment paths and the Git repository have no original-project dependency. This is Python-level open/listdir/scandir/chdir coverage, not an OS-wide native I/O trace; system Python/Tk and Windows remain normal prerequisites.",
      '', '## Dependency versions', '', '| Package | Validated and migrated version |','|---|---|',versions,
      '', '## Reproduction', '', 'From the new repository:', '', '```powershell',
      r'Set-Location C:\dev\codex\dual_tail_characterization',r'.\.venv\Scripts\python.exe -c "import dual_tail_characterization; print(dual_tail_characterization.__file__)"',
      r'.\.venv\Scripts\python.exe -m pytest -q -o addopts= --basetemp=migration/recheck_tmp',
      r'.\.venv\Scripts\python.exe scripts/release_reproducibility.py --output migration/reference_recheck',
      r'.\run_gui.bat','```',
      'The exact migration commands and audit-guard setup are retained in `run_migration_checks.py` and `check_execution.json`. That complete runner requires fresh output names before a repeat because its archived-export test refuses to overwrite an existing export.',
      '', '## Acceptance and backups', '',
      'The original OneDrive project has not been renamed or deleted. After inspecting the migrated GUI/editor and accepting this report, explicitly confirm acceptance before removing the original. Deleting a OneDrive-synced folder also deletes its cloud copy. This chat still belongs to the original workspace; continue future development in the new VS Code workspace/Codex sidebar.',
      'Keep future runs, test caches and temporary exports under C:\\dev or another non-OneDrive data directory. For each accepted future release, retain its immutable ZIP, Git bundle, checksum, manifest and dependency wheels in a dated backup directory, verify them with the supplied archive procedure, and copy that backup to a separate physical drive/offsite destination. No recurring job was scheduled.',
      '', 'Documentation checked: [Python venv recreation](https://docs.python.org/3.13/library/venv.html), [Codex IDE settings](https://learn.chatgpt.com/docs/ide/settings), [Codex IDE commands](https://learn.chatgpt.com/docs/ide/commands).',
    ]
    (OUT/'MIGRATION_REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=summary['status'],report=str(OUT/'MIGRATION_REPORT.md'),tests=testcount,reference_files_exact=len(refs)),indent=2))

if __name__=='__main__':main()
