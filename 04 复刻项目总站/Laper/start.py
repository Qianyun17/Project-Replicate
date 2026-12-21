"""Start the web editor on this machine only."""
import argparse
import os
from pathlib import Path
import sys

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=17849)
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    if not 1<=args.port<=65535:
        parser.error('端口范围为 1 至 65535')
    root=Path(__file__).resolve().parent/'04 程序源码'
    os.environ.setdefault('LAPER_HOME',str(Path.home()/'.laper-web'))
    os.environ['LAPER_SKILLS']=str(root/'skills')
    try:
        import reportlab, PIL
    except ImportError:
        raise SystemExit('请先在本目录执行 python3 -m pip install -r requirements.txt')
    os.execv(sys.executable,[sys.executable,'-B',str(root/'server.py'),'--port',str(args.port),'--direct']+([] if args.no_browser else ['--open']))

if __name__=='__main__':
    main()
