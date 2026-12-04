from datetime import datetime, timezone
try:
    from . import weather_timeline as timeline
except ImportError:
    import weather_timeline as timeline


def test_shared_axis_and_distinct_forecast():
    now=datetime(2026,11,15,12,tzinfo=timezone.utc)
    data={'points':[{'time':'2026-11-15T11:00:00+00:00','value':65},{'time':'2026-11-13T11:00:00+00:00','value':50}]}
    weather={'unit':'F','chart_hours':[{'time':'2026-11-15T13:00:00+00:00','temperature':66,'wind':'5 to 10 mph'}], 'gust_chart':[{'time':'2026-11-15T13:00:00+00:00','value':20}]}
    panels=timeline.panels(weather,data,{},now)
    assert len(panels)==3
    assert len({(p.data['axis_start'],p.data['axis_end'],p.data['now']) for p in panels})==1
    observed,forecast=panels[0].data['series']
    assert len(observed['points'])==1
    assert observed['color']!=forecast['color']
    assert not observed['dashed'] and forecast['dashed']
    assert panels[2].data['series'][1]['points'][0]['value']==10
    assert panels[2].data['series'][3]['points'][0]['value']==20
    assert panels[1].data['unit']=='in/h'


def test_gust_interval_and_conversion(monkeypatch):
    import json
    raw={'properties':{'windGust':{'uom':'wmoUnit:km_h-1','values':[{'validTime':'2026-11-15T12:00:00+00:00/PT3H','value':16.09344},{'validTime':'2026-11-15T15:00:00+00:00/PT1H','value':None}]}}}
    monkeypatch.setattr(timeline,'dependencies',lambda:(lambda url:json.dumps(raw),lambda *args:{'forecastGridData':'grid'}))
    rows=timeline.gusts({'weather':{'latitude':1,'longitude':2}})['points']
    assert len(rows)==3
    assert all(abs(r['value']-10)<.001 for r in rows)


def test_city_wind_missing_not_zero():
    try:
        from .city_weather import wind_rows
    except ImportError:
        from city_weather import wind_rows
    result=wind_rows({'data':[{'t':'2026-11-15 12:00','s':'2','g':'','f':'0,0'},{'t':'2026-11-15 13:00','s':'0','g':'3','f':'0,1'}]})
    assert result['gust']==[]
    assert result['wind'][1]['value']==0
    assert abs(result['wind'][0]['value']-4.4738726)<.001
    assert 'Specific city' not in result.get('error','')
