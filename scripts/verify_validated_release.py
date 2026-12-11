"""Verify a preserved release ZIP without extracting or modifying its contents."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    args = parser.parse_args()
    archive = args.archive.resolve()
    with archive.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    checksum = archive.with_name('archive_sha256.txt').read_text().split()[0]
    assert actual == checksum, 'Release archive SHA256 mismatch'
    with zipfile.ZipFile(archive) as saved:
        manifest = json.loads(saved.read('SHA256SUMS.json'))
        names = saved.namelist()
        assert len(names) == len(set(names)), 'Duplicate archive paths'
        assert set(names) == set(manifest) | {'SHA256SUMS.json'}, 'Archive inventory mismatch'
        for name, expected in manifest.items():
            with saved.open(name) as stream:
                measured = hashlib.file_digest(stream, 'sha256').hexdigest()
            assert measured == expected, 'Archived file hash mismatch: ' + name
    result = dict(status='passed', archive=str(archive), archive_sha256=actual,
                  verified_files=len(manifest), method='SHA256 of ZIP and every contained file')
    archive.with_name('archive_verification.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
