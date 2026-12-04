import math
from datetime import datetime, timedelta, timezone
try:
    from . import environment
except ImportError:
    import environment


SETTINGS = {'home_assistant': {'enabled': True, 'entities': {'temperature': 'sensor.demo_temperature', 'humidity': 'sensor.demo_humidity', 'aqi': 'sensor.demo_aqi', 'rain': 'sensor.demo_rain'}}}


def test_readings_preserve_units_and_reject_unavailable(monkeypatch):
    rows = {
        'sensor.demo_temperature': {'state':'69.0','attributes':{'unit_of_measurement':'°F'}},
        'sensor.demo_humidity': {'state':'unavailable','attributes':{'unit_of_measurement':'%'}},
        'sensor.demo_aqi': {'state':'14','attributes':{'unit_of_measurement':'AQI'}},
    }
    monkeypatch.setattr(environment,'read',lambda config, path:rows[path.removeprefix('states/')])
    result=environment.environment(SETTINGS)
    assert result['temperature']['value']=='69'
    assert result['temperature']['unit']=='°F'
    assert result['humidity']['value']=='—'
    assert result['aqi']['value']=='14'
    assert environment.numeric('nan') is None


def test_history_skips_nonnumeric_and_bounds_payload(monkeypatch):
    rows=[{'state':str(i),'last_changed':datetime(2026,11,15,0,i%60,tzinfo=timezone.utc).isoformat()} for i in range(200)]
    rows.append({'state':'unknown','last_changed':rows[-1]['last_changed']})
    monkeypatch.setattr(environment,'read',lambda config, path:[rows])
    result=environment.history({**SETTINGS, 'timezone': 'UTC'})
    assert len(result['points'])==100
    assert result['points'][0]['value']==0
    assert result['points'][-1]['value']==199


def test_rain_intensity_units_history_and_current(monkeypatch):
    now = datetime.now(timezone.utc)
    def timestamp(hours_ago):
        return (now - timedelta(hours=hours_ago)).isoformat()

    def read(config, path):
        if path.startswith('states/'):
            return {'state':'2.54','attributes':{'unit_of_measurement':'mm/h'},'last_updated':timestamp(0)}
        return [[{'state':'0','last_changed':timestamp(25)},{'state':'unavailable','last_changed':timestamp(2)},{'state':'5.08','last_changed':timestamp(1)}]]
    monkeypatch.setattr(environment,'read',read)
    result=environment.rain_history(SETTINGS)
    assert result['unit']=='in/h'
    assert abs(result['points'][-1]['value']-.1)<.00001
    assert abs(result['points'][-2]['value']-.2)<.00001
    assert len(result['points'])==3
