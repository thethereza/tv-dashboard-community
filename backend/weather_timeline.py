"""Measured and predicted weather on a shared 48-hour axis."""
from datetime import datetime, timedelta, timezone
import json
import re


def dependencies():
    try:
        from .providers import fetch
        from .nws_weather import endpoints
    except ImportError:
        from providers import fetch
        from nws_weather import endpoints
    return fetch, endpoints


def gusts(config):
    fetch, endpoints = dependencies()
    c = config['weather']
    p = json.loads(fetch(endpoints(float(c['latitude']),float(c['longitude']))['forecastGridData']))['properties']
    quantity = p.get('windGust',{})
    result=[]
    for row in quantity.get('values',[]):
        if row.get('value') is None:
            continue
        start, duration = row['validTime'].split('/')
        at = datetime.fromisoformat(start)
        match = re.fullmatch(r'P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?',duration)
        if not match:
            continue
        days,hours,minutes,seconds = [int(v or 0) for v in match.groups()]
        length = timedelta(days=days,hours=hours,minutes=minutes,seconds=seconds)
        value = row['value']
        unit = quantity.get('uom','')
        value = value/1.609344 if 'km_h' in unit else value*2.236936 if 'm_s' in unit else value
        while at < datetime.fromisoformat(start)+length:
            result.append(dict(time=at.isoformat(),value=value))
            at += timedelta(hours=1)
    return {"points":result}


def panels(weather, history, observed, now=None):
    try:
        from .protocol import Panel
    except ImportError:
        from protocol import Panel
    now = now or datetime.now(timezone.utc)
    start,end = now-timedelta(hours=24),now+timedelta(hours=24)
    def bounded(points, future):
        rows=[]
        for p in points:
            at = datetime.fromisoformat(p['time'].replace('Z','+00:00'))
            if (now <= at <= end) if future else (start <= at <= now):
                rows.append(dict(time=at.isoformat(),x=int(at.timestamp()*1000),value=p['value']))
        return sorted(rows,key=lambda p:p['time'])
    def line(label,points,future=False,gust=False,step=False):
        data=bounded(points,future)
        if step:
            held=[]
            for point in data:
                if held and point['x']>held[-1]['x']:
                    held.append(dict(point,x=point['x']-1,value=held[-1]['value']))
                held.append(point)
            data=held
        return dict(label=label,points=data,dashed=future,color=('#F4A1D0' if future else '#B9A7F5') if gust else ('#F5BC76' if future else '#8BD7E8'))
    hours=weather.get('chart_hours',[])
    def forecast(key):
        rows=[]
        for h in hours:
            v=h.get(key)
            if key=='wind':
                values=re.findall(r'[0-9.]+',v or '')
                v=max(map(float,values)) if values else None
            if v is not None:
                rows.append(dict(time=h['time'],value=v))
        return rows
    past=history.get('points',[])
    unit='°'+weather.get('unit','F')
    if unit=='°C':
        past=[dict(p,value=(p['value']-32)*5/9) for p in past]
    specs=[
        ('temperature','Temperature',unit,[line('Home Assistant observations',past),line('NWS forecast',forecast('temperature'),True)],'Home Assistant observations · NWS forecast'),
        ('rain','Rain intensity','in/h',[line('OpenWeatherMap history',observed.get('rain',[]),step=True),line('MET forecast',weather.get('rain_chart',[]),True)],(observed.get('rain_source', 'City gauge observations') if observed.get('rain') else 'Past rainfall unavailable')+' · MET forecast hourly mean'),
        ('wind','Wind & gusts','mph',[line('Wind observed',observed.get('wind',[])),line('Wind forecast',forecast('wind'),True),line('Gust observed',observed.get('gust',[]),gust=True),line('Gust forecast',weather.get('gust_chart',[]),True,True)],observed.get('wind_source','City wind observations')+' · NWS forecast'),
    ]
    result=[]
    for key,title,units,series,source in specs:
        result.append(Panel(id='weather.'+key,type='chart',title=title,action_id='weather',span=6,height=112,data=dict(series=series,unit=units,source=source,axis_start=int(start.timestamp()*1000),axis_end=int(end.timestamp()*1000),now=int(now.timestamp()*1000),timezone=weather.get('timezone','UTC'),zero_baseline=key!='temperature')))
    return result
