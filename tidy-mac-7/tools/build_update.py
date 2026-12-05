"""Build a complete compatible 7.x code snapshot, not a launcher or schema update."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-version', required=True, help='Exact version installed on target')
    args = parser.parse_args()
    ver = (ROOT / 'VERSION.txt').read_text().strip()
    for v in (ver, args.base_version):
        if not re.fullmatch(r'7\.\d+(?:\.\d+)?', v):
            parser.error('Only compatible 7.x versions are supported')
    if tuple(map(int, ver.split('.'))) <= tuple(map(int, args.base_version.split('.'))):
        parser.error('VERSION.txt must be newer than --base-version')
    files = {'VERSION.txt': (ROOT / 'VERSION.txt').read_bytes()}
    for p in sorted((ROOT / 'tidy7').glob('*.py')):
        if not re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]*\.py', p.name) or p.is_symlink():
            parser.error(f'Unexpected source: {p.name}')
        data = p.read_bytes()
        compile(data, p.name, 'exec')
        files['tidy7/' + p.name] = data
    manifest = dict(protocol=1, catalog=1, base_version=args.base_version, version=ver,
                    files={k: hashlib.sha256(v).hexdigest() for k, v in files.items()})
    metadata = json.dumps(manifest).encode()
    if len(files)+1 > 100 or sum(map(len, files.values()))+len(metadata)>8*1024*1024:
        parser.error('Snapshot exceeds installed updater limits')
    out = ROOT / 'dist' / f'Tidy-Mac-{ver}.tidyupdate'
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json', metadata)
        for name, data in files.items():
            z.writestr(name, data)
    print(out)

if __name__ == '__main__':
    main()
