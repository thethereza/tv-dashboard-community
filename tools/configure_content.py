"""Configure weather or add a private iCalendar feed without putting its URL in shell history."""
import argparse
import getpass
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode,urlparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.providers import CONFIG,ROOT,fetch
p=argparse.ArgumentParser(description=__doc__)
sub=p.add_subparsers(dest='command',required=True)
w=sub.add_parser('weather');w.add_argument('city');w.add_argument('--result',type=int);w.add_argument('--unit',choices=['celsius','fahrenheit'],default='celsius')
c=sub.add_parser('calendar');c.add_argument('--name',required=True)
a=p.parse_args()
config=json.loads(CONFIG.read_text() if CONFIG.exists() else (ROOT/'backend/content.example.json').read_text())
if a.command=='weather':
    rows=json.loads(fetch('https://geocoding-api.open-meteo.com/v1/search?'+urlencode(dict(name=a.city,count=10,language='en',format='json')))).get('results',[])
    if not rows:raise SystemExit('No locations found; try the nearest city')
    if a.result is None:
        for i,r in enumerate(rows,1):print(i,r['name'],r.get('admin1',''),r.get('country',''),r['latitude'],r['longitude'])
        raise SystemExit('Run again with --result NUMBER to select the correct location')
    if not 1<=a.result<=len(rows):raise SystemExit('Invalid result number')
    r=rows[a.result-1];config['weather']=dict(enabled=True,latitude=r['latitude'],longitude=r['longitude'],label=r['name']+', '+r.get('admin1',r.get('country','')),unit=a.unit)
    config['timezone']=r.get('timezone',config['timezone'])
else:
    url=getpass.getpass('Private iCalendar URL (hidden): ').strip()
    if urlparse(url).scheme not in {'https','webcal'}:raise SystemExit('Use an HTTPS or webcal feed URL')
    feeds = config.get('calendars', {}).get('feeds', [])
    config['calendars'] = {'enabled': True, 'feeds': [feed for feed in feeds if feed['name'] != a.name] + [dict(name=a.name, url=url)]}
CONFIG.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
tmp=CONFIG.with_suffix('.tmp')
fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
with os.fdopen(fd,'w') as f:json.dump(config,f,indent=2)
tmp.replace(CONFIG);CONFIG.chmod(0o600)
print('Configuration saved privately. Start with: .venv/bin/python -m backend.run')
