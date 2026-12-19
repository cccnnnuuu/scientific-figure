"""Install this repository's skill in one existing project, preserving prior edits."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent / 'scientific-figure'


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project',required=True,type=Path,help='An existing project directory')
    args=ap.parse_args()
    project=args.project.expanduser().resolve()
    if not project.is_dir() or project.is_relative_to(SOURCE):
        ap.error('Select a project outside the source skill directory.')
    parent=project/'.agents'/'skills'
    target=parent/SOURCE.name
    if not target.resolve().is_relative_to(project):
        ap.error('The destination points outside the selected project.')
    if target.exists() or target.is_symlink():
        ap.error(f'Existing skill preserved. Compare versions before updating: {target}')
    subprocess.run([sys.executable,'-B','-X','utf8',str(SOURCE/'scripts'/'build_atlas.py'),'--check'],
                   check=True)
    for p in SOURCE.rglob('*'):
        if p.is_symlink():
            ap.error('Unexpected symbolic link in the skill: '+p.name)
    parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(SOURCE,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc','.DS_Store',
                                                               'Thumbs.db','.env*','*.local.*'))
    print('Installed in',target)
    print('Open',target/'科研绘图案例.html')


if __name__=='__main__':
    main()
