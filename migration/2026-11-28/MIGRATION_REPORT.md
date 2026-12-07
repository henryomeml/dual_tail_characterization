# Migration verification — 2026-11-28

**Status: verified; original OneDrive folder retained pending user acceptance.**

Old: `C:\Users\henry\OneDrive\Documents\ChatGPT\dual_tail_characterization`  
New: `C:\dev\codex\dual_tail_characterization`  
Independent backup: `C:\Users\henry\Backups\dual_tail_characterization\validated-2026-11-28`

Validated tag: `validated-2026-11-28` → `0247f0145c2a5a75843885ac5ceedc64b3dda8e0`. The annotated tag object is unchanged. Development branch: `codex/migrate-local-2026-11-28`.
The new branch was created from the copied working branch, retaining its staged, unstaged and untracked implementation. It was not reset to the tag; the tag remains the immutable validated snapshot. Nothing was pushed.

## Preservation and copy

The supplied ZIP verifier passed on the original, independent backup and migrated release: 6,509 member hashes, plus the complete archive SHA256 `9afa68db307c9c8edab50a7dbaa8fc7a33cad7f14ebb1bbb09099c0ddadf9cc7`. `SHA256SUMS.json` is at the root inside the ZIP, and is also extracted in the backup folder. The Git bundle passed `git bundle verify`.
All 8,156 preserved project files (11,662,285,667 bytes) were copied with matching SHA256 hashes and file counts, including `.git`, hidden project files, configurations, reference arrays, runs, drawings, release archives and dependency wheels. The copied staging index initially matched byte for byte. Before copying, every preserved source file was read completely; none remained marked offline. No symlink/junction dependencies or external Git object store were found, and there was one Git worktree.
Free space before copying: 180.82 GiB; calculated copy + backup + environment allowance: 20.19 GiB. Old `.venv`, the release test environment, build products and disposable pytest/Python caches were excluded; their exact paths are in `copy_verification.json`.
After all new checks, 6,389 copied historical reference/release-evidence files were rehashed and remain unchanged. The release ZIP and historical reports were not rewritten. The integrity verifier's report was redirected to `release_integrity.json`, retaining all original verification assertions.
The backup is outside OneDrive but on the same physical C: disk. The removable D: drive reported no capacity. A second physical/offsite copy remains advisable; this copy protects against synced-folder deletion, not disk failure.

## Recreated environment and active paths

A fresh isolated `.venv` was created with Python **3.13.2 x64**, the exact validated interpreter version and architecture. Runtime and build dependencies were installed offline from preserved wheels. The application was installed with `--no-build-isolation --no-deps -e .`, so normal imports resolve to the new `src/dual_tail_characterization` checkout. No relocated environment was reused.
Path-only changes, recorded individually in `path_changes.json`:
- `.vscode/settings.json`
- `.vscode/launch.json`
- `.vscode/tasks.json`
- `dual_tail_characterization.code-workspace`
- `README.md`
- `migration/2026-11-28/configurations/separated_centers.json`
- `.git/info/exclude`
The existing GUI launcher already changes directory to its own folder. GUI preset outputs remain relative (`runs/gui`), which resolves inside the new checkout. The separately saved active separated-centers configuration uses `runs/gui`; historical snapshots retain their original absolute paths as provenance. When using a historical snapshot for a new generation, select a new output root or load the separate active configuration.
VS Code explicitly selects `C:\dev\codex\dual_tail_characterization\.venv\Scripts\python.exe`, confirmed by its visible Python 3.13.2 (.venv) status. Window-scoped settings are also stored in the `.code-workspace` file; launch/task working directories use `${workspaceFolder}`. The preview Python-environment selector is disabled for this workspace after discovery timeouts. Saved data is excluded only from analysis/watching. Built-in Copilot features are disabled for this workspace via `chat.disableAIFeatures`, after DevTools attributed 83.49% of a sampled ten-second stalled extension-host interval to Copilot Chat. No extension was uninstalled or updated. These settings are reversible and separate from the release tag.
Codex editor status: Codex sidebar rendered successfully after workspace-scoped Copilot isolation: Chats list and Do anything composer visible; no agent prompt was sent. See `workspace_opening.json` for observations and recovery attempts. The original redundant editor window was closed. Original staged changes remain exactly equal to the recorded binary staged patch.

## Verification results

| Check | Result | Duration | Evidence |
|---|---|---|
| source_import | passed | 176.0 s | source_import.log |
| release_integrity | passed | 115.1 s | release_integrity.log |
| regression | passed | 764.6 s | regression.log |
| archived_GUI | passed | 366.1 s | archived_GUI.log |
| reference_reproduction | passed | 256.0 s | reference_reproduction.log |
Regression suite: **394 passed**, zero failures/errors. The archived-run GUI displayed both overlays, kept waveform samples and all five analysis groups exact, and exported under `C:\dev\codex\dual_tail_characterization\migration\2026-11-28\archived_export`. GUI values agree with JSON exactly; workbook values use absolute tolerance 1e-12.
Archived-waveform reanalysis and saved-configuration regeneration passed. The reproducibility report separates 22 exact/bitwise checks from 3 VEC comparisons at 1e-12 dB. No accepted reference value or tolerance was changed.
The source-import check and all verification commands ran with an inherited Python filesystem audit guard that rejects access under the old project. The guard self-test rejected a deliberate old-folder read before data access. Actual workloads recorded zero blocked attempts over 5 processes and 8,660 audited filesystem operations. Fresh environment paths and the Git repository have no original-project dependency. This is Python-level open/listdir/scandir/chdir coverage, not an OS-wide native I/O trace; system Python/Tk and Windows remain normal prerequisites.

## Dependency versions

| Package | Validated and migrated version |
|---|---|
| colorama | 0.4.6 |
| contourpy | 1.3.1 |
| cycler | 0.12.1 |
| et-xmlfile | 2.0.0 |
| fonttools | 4.56.0 |
| iniconfig | 2.3.0 |
| kiwisolver | 1.4.8 |
| matplotlib | 3.10.0 |
| numpy | 2.2.2 |
| openpyxl | 3.1.5 |
| packaging | 24.2 |
| pillow | 11.1.0 |
| pluggy | 1.6.0 |
| pygments | 2.19.1 |
| pyparsing | 3.2.1 |
| pytest | 9.0.2 |
| python-dateutil | 2.9.0.post0 |
| scipy | 1.15.1 |
| six | 1.17.0 |
| setuptools | 75.8.0 |
| wheel | 0.45.1 |

## Reproduction

From the new repository:

```powershell
Set-Location C:\dev\codex\dual_tail_characterization
.\.venv\Scripts\python.exe -c "import dual_tail_characterization; print(dual_tail_characterization.__file__)"
.\.venv\Scripts\python.exe -m pytest -q -o addopts= --basetemp=migration/recheck_tmp
.\.venv\Scripts\python.exe scripts/release_reproducibility.py --output migration/reference_recheck
.\run_gui.bat
```
The exact migration commands and audit-guard setup are retained in `run_migration_checks.py` and `check_execution.json`. That complete runner requires fresh output names before a repeat because its archived-export test refuses to overwrite an existing export.

## Acceptance and backups

The original OneDrive project has not been renamed or deleted. After inspecting the migrated GUI/editor and accepting this report, explicitly confirm acceptance before removing the original. Deleting a OneDrive-synced folder also deletes its cloud copy. This chat still belongs to the original workspace; continue future development in the new VS Code workspace/Codex sidebar.
Keep future runs, test caches and temporary exports under C:\dev or another non-OneDrive data directory. For each accepted future release, retain its immutable ZIP, Git bundle, checksum, manifest and dependency wheels in a dated backup directory, verify them with the supplied archive procedure, and copy that backup to a separate physical drive/offsite destination. No recurring job was scheduled.

Documentation checked: [Python venv recreation](https://docs.python.org/3.13/library/venv.html), [Codex IDE settings](https://learn.chatgpt.com/docs/ide/settings), [Codex IDE commands](https://learn.chatgpt.com/docs/ide/commands), [workspace-scoped built-in Copilot controls](https://code.visualstudio.com/docs/setup/copilot).
