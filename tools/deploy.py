"""Install the debug dashboard on an authorized device without logging its token."""
import argparse
from pathlib import Path
import shutil
import subprocess
from xml.sax.saxutils import escape

root=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial',required=True)
    parser.add_argument('--backend',required=True)
    parser.add_argument('--token-file',type=Path,default=root/'.runtime/token')
    parser.add_argument('--reverse',type=int,help='Forward this device loopback port to this computer over ADB')
    args=parser.parse_args()
    adb=shutil.which('adb') or str(Path.home()/'.local/bin/adb')
    token=args.token_file.read_text().strip()
    if not token: parser.error('Token file is empty')
    if args.reverse is not None and not 1<=args.reverse<=65535: parser.error('Invalid port')
    def call(*parts,**kwargs):return subprocess.run([adb,'-s',args.serial,*parts],check=True,**kwargs)
    state=call('get-state',capture_output=True,text=True).stdout.strip()
    if state!='device': parser.error('Authorize the device debugging prompt first')
    call('install','-r',str(root/'android/app/build/outputs/apk/debug/app-debug.apk'))
    call('shell','am','force-stop','dev.dashboard')
    if args.reverse: call('reverse',f'tcp:{args.reverse}',f'tcp:{args.reverse}')
    call('shell','run-as','dev.dashboard','mkdir','-p','shared_prefs')
    xml='<map><string name="backend">'+escape(args.backend.rstrip('/'))+'</string><string name="token">'+escape(token)+'</string></map>'
    call('shell','-T','run-as','dev.dashboard','tee','shared_prefs/connection.xml',input=xml.encode(),stdout=subprocess.DEVNULL)
    call('shell','run-as','dev.dashboard','chmod','600','shared_prefs/connection.xml')
    call('shell','appops','set','dev.dashboard','SYSTEM_ALERT_WINDOW','allow')
    call('shell','am','start','-n','dev.dashboard/.DashboardActivity')
    print('Dashboard installed and launched; launcher settings unchanged.')
if __name__=='__main__':main()
