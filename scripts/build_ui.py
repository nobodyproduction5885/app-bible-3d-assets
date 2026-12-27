"""Recompile the prebuilt dependency-free reviewer with an installed TypeScript CLI."""
from pathlib import Path
import argparse,json,shutil,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tsc',help='Explicit installed tsc path');a=p.parse_args()
    executable=a.tsc or shutil.which('tsc')
    if not executable:raise SystemExit('TypeScript compiler is not installed. Ordinary use works with ui/dist; no installation attempted.')
    version=subprocess.run([executable,'--version'],capture_output=True,text=True,check=True).stdout.strip()
    result=subprocess.run([executable,'-p',str(ROOT/'ui/tsconfig.json')],cwd=ROOT,check=False)
    if result.returncode:return result.returncode
    for name in ('index.html','style.css'):shutil.copy2(ROOT/'ui'/name,ROOT/'ui/dist'/name)
    print(json.dumps({'status':'PASS','compiler':version,'prebuilt':'ui/dist','runtime_dependencies':0}));return 0
if __name__=='__main__':raise SystemExit(main())
