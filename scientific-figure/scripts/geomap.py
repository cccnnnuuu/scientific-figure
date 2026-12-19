"""Build one or more comparable study-area maps from a local JSON configuration."""
import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('config',type=Path,nargs='?',help='Local UTF-8 JSON file. See references/geospatial.md.')
    ap.add_argument('--demo',action='store_true',help='Use synthetic inputs in a temporary directory')
    ap.add_argument('--out',type=Path,required=True,help='New or empty directory')
    ap.add_argument('--journal',help='Optional single journal profile, e.g. HESS or JoH:RS')
    args=ap.parse_args()
    if bool(args.config)==args.demo:
        ap.error('Provide either a config file or --demo')
    os.environ.setdefault('MPLBACKEND','Agg')
    # A Windows virtual environment under a Unicode path may lack a default PROJ lookup.
    proj=Path(sys.prefix)/'Lib/site-packages/rasterio/proj_data'
    if (proj/'proj.db').is_file() and not os.environ.get('PROJ_DATA'):
        os.environ['PROJ_DATA']=str(proj)
    try:
        from geospatial.run import generate
        if args.demo:
            from geospatial.demo import create
            with TemporaryDirectory(prefix='demo-map-') as demo:
                generate(create(Path(demo)),args.out,args.journal)
        else:
            generate(args.config,args.out,args.journal)
    except ModuleNotFoundError as e:
        ap.error(f'Missing {e.name}. Install with {sys.executable} -m pip install -r '
                 f'{Path(__file__).resolve().parent / "geospatial" / "requirements.txt"}')
    except (ValueError,KeyError,FileNotFoundError,FileExistsError,ArithmeticError) as e:
        ap.error(str(e))


if __name__=='__main__':
    main()
