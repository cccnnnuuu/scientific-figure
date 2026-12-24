"""Offline review of a prospective distribution tree, before staging files in Git."""
import argparse
from hashlib import sha256
from pathlib import Path
import json
import re
import sys
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
SKILL=ROOT/'scientific-figure'
sys.path.insert(0,str(SKILL/'scripts'))
from build_atlas import catalog, DEFAULT, LEGACY, verify_package

IGNORED_DIRS={'.git','.venv','__pycache__','.pytest_cache'}
BUNDLED_PNG={'examples/atlas.png','examples/fusion.png','examples/architecture-gallery.png','examples/geo.png'}
# Only these original PNGs are designated for the README. Recheck visible
# values, metadata and permissions before accepting a different file or digest.
SHOWCASE={
    'examples/showcase/itransformer-dsf.png': '65dd378d4d48ea7db96901b7219874fa0dbe0fe58005f87f5bd03e920a3263c6',
    'examples/showcase/gwsa-maps.png': '9529c24aaef7501d14a96e19a9cdc4f0eb68215674b1fa440f090f7f6db4bea9',
    'examples/showcase/gwsa-workflow.png': 'ff67c03d119050cc8bf206386b4e7c2440c2acb485d2979acc1dab1dc2826bd4',
}
EXT={'.md','.py','.yaml','.yml','.txt','.json','.template','.svg'}
VENDOR='scientific-figure/scripts/geospatial/_vendor/'
SPECIAL={'.gitattributes','.gitignore','LICENSE','NOTICE',VENDOR+'NOTICE',VENDOR+'plot_function/LICENSE'}


def inspect():
    issues=[]
    # Check LF-normalized upstream files, including the attribution, on all platforms.
    library=ROOT/VENDOR/'plot_function'
    license_path=library/'LICENSE'
    code=b''.join(p.name.encode()+b'\x00'+p.read_text(encoding='utf8').encode()
                  for p in sorted(library.glob('*.py'),key=lambda f:f.name))
    if (not (ROOT/VENDOR/'NOTICE').is_file() or not license_path.is_file()
            or sha256(license_path.read_text(encoding='utf8').encode()).hexdigest()!='2649ad8884427caaf2fa25bf1a6847351843319b9e0d9fbc70e9e79b183b9956'
            or sha256(code).hexdigest()!='9a2fe2a03591ef91db214e18dd889759d67eebdbb38c5c15960426dffe54e7a2'):
        issues.append('Verify plot-function sources, revision and MIT attribution before distribution.')
    rows=catalog()
    src_hashes=set()
    for index in ('cases.json','architecture_cases.json'):
        records=json.loads((SKILL/'references'/index).read_text(encoding='utf8'))['cases']
        src_hashes.update(c['sha256'] for c in records)
    try:
        verify_package(rows)
        print(f'Verified {len(rows)} embedded WebP previews, catalog, page template and compatibility link.')
    except (OSError,ValueError) as exc:
        issues.append('Offline atlas: '+str(exc))
    for row in rows:
        if 'src' in row or row['scope']!='整图' or not row['links'] or any(not url.startswith(
            ('https://doi.org/','https://arxiv.org/abs/','https://proceedings.neurips.cc/'))
            for url in row['links'].values()):
            issues.append('Review source material for '+row['id'])
    readme=(ROOT/'README.md').read_text(encoding='utf8')
    for key in SHOWCASE:
        if not (ROOT/key).is_file() or not re.search(r'!\[[^\]]+\]\('+re.escape(key)+r'\)',readme):
            issues.append('Missing showcase file or README preview: '+key)
    files=0
    for path in ROOT.rglob('*'):
        rel=path.relative_to(ROOT)
        if any(d in IGNORED_DIRS for d in rel.parts):
            continue
        key=rel.as_posix()
        if path.name in {'library.json','originals.json','last-import.json','statistics.json','.import.lock'}:
            issues.append('Personal library file inside the release: '+key)
            continue
        if path.is_symlink():
            issues.append('Symbolic link: '+key)
            continue
        if not path.is_file():
            continue
        files+=1
        # The entire HTML was compared byte-for-byte against the template,
        # public catalog and fixed WebP payload. All other HTML stays restricted.
        if path==DEFAULT:
            continue
        digest=sha256(path.read_bytes()).hexdigest()
        if digest in src_hashes:
            issues.append('Reference image inside the release: '+key)
            continue
        if key.startswith('examples/showcase/'):
            if digest!=SHOWCASE.get(key):
                issues.append('Unreviewed or changed showcase file: '+key)
            continue
        if key in BUNDLED_PNG:
            continue
        if (path!=LEGACY and path.suffix.lower() not in EXT and key not in SPECIAL
                or set(rel.parts)&{'source','review','work','insets','private','.agents','.codex','editable'}
                or path.name.startswith('.env')):
            issues.append('Review unexpected file: '+key)
            continue
        content=path.read_text(encoding='utf-8-sig')
        for pattern in (r'file:/[/\\]',r'(?i)(?:[a-z]:[\\/]+users[\\/]|/(?:Users|home)/[^/]+/)',
                        r'-----BEGIN [A-Z]* ?PRIVATE KEY-----\s', r'gh[pousr]_[A-Za-z0-9]{30,}',
                        r'github_pat_[a-zA-Z0-9_]{30,}', r'data:image/(?:png|jpe?g);base64,[A-Za-z0-9+/]{90}'):
            if re.search(pattern,content):
                issues.append('Review private path or embedded data: '+key)
                break
        if path.suffix=='.svg':
            svg=ET.fromstring(content)
            if svg.findall('.//{*}image') or svg.findall('.//{*}script'):
                issues.append('Unexpected embedded resource: '+key)
        if path.suffix=='.md':
            for link in re.findall(r'\]\(([^)]+)\)',content):
                if link.startswith(('https://','http://','#')):
                    continue
                dest=(path.parent/link.split('#')[0]).resolve()
                if not dest.is_relative_to(ROOT) or not dest.exists():
                    issues.append('Unresolved Markdown link: '+key+' -> '+link)
    print(files,'files reviewed,',len(rows),'whole figures,',
          sum(len(c['details']) for c in rows),'panel notes,',
          sum(bool(c['links']) for c in rows),'records with source links.')
    return issues


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--strict',action='store_true',help='Also fail on a missing license file')
    args=ap.parse_args()
    issues=inspect()
    if not any(p.is_file() and p.stat().st_size for p in (ROOT/'LICENSE',ROOT/'LICENSE.md',ROOT/'LICENSE.txt')):
        print('PENDING: repository license not selected. Check ownership and third-party permissions.')
        if args.strict:
            issues.append('License file missing.')
    if issues:
        raise SystemExit('\n'.join(issues))
    print('Automated file checks passed. Review distribution rights and the actual staged file list separately.')
