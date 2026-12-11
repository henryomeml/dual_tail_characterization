"""Run the supplied verifier, redirecting only its report to migration evidence."""
import runpy,sys
from pathlib import Path
from unittest.mock import patch

root=Path.cwd();report=root/'migration/2026-11-28/release_integrity.json'
write=Path.write_text
def migration_report(path,*args,**kwargs):
    if path.name=='archive_verification.json':return write(report,*args,**kwargs)
    return write(path,*args,**kwargs)
sys.argv=['scripts/verify_validated_release.py','--archive',str(root/'validation_releases/2026-11-28/validated-2026-11-28.zip')]
with patch.object(Path,'write_text',migration_report):
    runpy.run_path(str(root/'scripts/verify_validated_release.py'),run_name='__main__')
