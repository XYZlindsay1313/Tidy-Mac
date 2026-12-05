"""Reproduce the original macOS app layout from the repository sources."""
from pathlib import Path
import plistlib
import stat
import zipfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    version = (ROOT / 'VERSION.txt').read_text().strip()
    info = plistlib.loads((ROOT / 'macos/Info.plist').read_bytes())
    info['CFBundleShortVersionString'] = version
    info['CFBundleVersion'] = ''.join(version.split('.'))
    output = ROOT / 'dist' / f'Tidy-Mac-{version}-M1.app.zip'
    output.parent.mkdir(exist_ok=True)
    prefix = 'Tidy Mac 7.app/Contents/'
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as z:
        def add(name, data, mode=0o644):
            entry = zipfile.ZipInfo(prefix + name)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | mode) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(entry, data)
        add('Info.plist', plistlib.dumps(info))
        add('MacOS/launch', (ROOT / 'launch').read_bytes(), 0o755)
        for name in ['START HERE.txt', 'VERSION.txt', 'requirements.txt', 'updater.py']:
            add('Resources/' + name, (ROOT / name).read_bytes())
        for file in sorted((ROOT / 'tidy7').glob('*.py')):
            add('Resources/tidy7/' + file.name, file.read_bytes())
    print(output)

if __name__ == '__main__':
    main()
