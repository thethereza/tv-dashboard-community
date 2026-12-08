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


def test_sensor_history_batches_entities_and_preserves_time_and_gaps(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    entities = {'temperature': 'sensor.demo_temperature', 'power': 'sensor.demo_power', 'aqi': 'sensor.demo_aqi'}
    config = {'home_assistant': {'enabled': True, 'trend_entities': entities}}

    def read(config, path):
        request = urlsplit(path)
        assert request.path.startswith('history/period/')
        query = parse_qs(request.query)
        assert set(query['filter_entity_id'][0].split(',')) == set(entities.values())
        start = datetime.fromisoformat(request.path.rsplit('/', 1)[1])
        end = datetime.fromisoformat(query['end_time'][0])
        assert end - start == timedelta(hours=3)

        def row(at, value, **fields):
            return dict(fields, state=value, last_changed=at.isoformat())

        return [
            [row(start - timedelta(minutes=1), '17', entity_id='sensor.demo_aqi')],
            [row(start + timedelta(hours=1), '650', entity_id='sensor.demo_power'),
             row(start + timedelta(hours=2), 'unavailable')],
        ]

    monkeypatch.setattr(environment, 'read', read)
    history = environment.sensor_history(config)
    assert history['aqi'] == [{'position': 0, 'value': 17}]
    assert history['power'] == [{'position': 1/3, 'value': 650}, {'position': 2/3, 'value': None}]
    assert history['temperature'] == []


def test_unconfigured_trends_do_not_query_home_assistant(monkeypatch):
    def forbidden(config, path):
        raise AssertionError("Unconfigured trends queried Home Assistant")

    monkeypatch.setattr(environment, 'read', forbidden)
    for config in ({}, SETTINGS, {'home_assistant': {'enabled': False, 'trend_entities': {'power': 'sensor.demo_power'}}}):
        assert environment.sensor_readings(config) == {}
        assert environment.sensor_history(config) == {}


def test_live_trend_readings_request_only_configured_entities(monkeypatch):
    config = {'home_assistant': {'enabled': True, 'trend_entities': {'power': 'sensor.demo_power'}}}

    def read(config, path):
        assert path == 'states/sensor.demo_power'
        return {'state': '412.8', 'attributes': {'unit_of_measurement': 'W'}}

    monkeypatch.setattr(environment, 'read', read)
    assert environment.sensor_readings(config) == {
        'power': {'value': '412.8', 'unit': 'W', 'updated': ''},
    }
