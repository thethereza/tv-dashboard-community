"""Local NOAA station measurements, without airport substitution."""
import json
import math
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode


def fetch(url):
    try:
        from .providers import fetch as get
    except ImportError:
        from providers import fetch as get
    return get(url)


def number(value):
    try:
        value=float(value)
        return value if math.isfinite(value) else None
    except (TypeError,ValueError):
        return None


def wind_rows(document):
    result=dict(wind=[],gust=[],station='',wind_source='NOAA station')
    for row in document.get('data',[]):
        try:
            at=datetime.fromisoformat(row['t']).replace(tzinfo=timezone.utc).isoformat()
        except (ValueError,KeyError):
            continue
        flags=row.get('f','0,0').split(',')
        for index,(key,field) in enumerate([('wind','s'),('gust','g')]):
            value=number(row.get(field))
            if value is not None and value>=0 and (index>=len(flags) or flags[index]=='0'):
                result[key].append(dict(time=at,value=value*2.2369362921))
    return result


def observations(config):
    now=datetime.now(timezone.utc)
    query=urlencode(dict(product='wind',application='tv-dashboard',station=config['noaa_observations']['station'],begin_date=(now-timedelta(hours=25)).strftime('%Y%m%d %H:%M'),end_date=now.strftime('%Y%m%d %H:%M'),time_zone='gmt',units='metric',format='json',interval='h'))
    doc=json.loads(fetch('https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?'+query))
    result=wind_rows(doc)
    if not result['wind']:
        raise ValueError('NOAA wind observations unavailable')
    return result
