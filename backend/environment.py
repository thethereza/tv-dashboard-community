"""Read-only HA readings and recorded temperature history; credentials stay local."""
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

try:
    from .integrations import enabled, require
except ImportError:
    from integrations import enabled, require


def request(config, path, data=None):
    settings = require(config, 'home_assistant')
    token = Path(settings['token_file']).read_text().strip()
    req = Request(settings['url'].rstrip('/') + '/api/' + path, data=data,
                  headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    with urlopen(req, timeout=8) as response:
        return json.load(response)

def read(config, path):
    return request(config, path)

def numeric(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (ValueError, TypeError):
        return None

def read_state(config, entity):
    data = read(config, 'states/' + entity)
    value = numeric(data.get('state'))
    unit = data.get('attributes', {}).get('unit_of_measurement', '')
    return {'value': f'{value:g}' if value is not None else '—', 'unit': unit, 'updated': data.get('last_updated', '')}


def environment(config):
    result = {}
    for key, entity in require(config, 'home_assistant').get('entities', {}).items():
        try:
            result[key] = read_state(config, entity)
        except Exception:
            result[key] = {'value': '—', 'unit': '', 'updated': ''}
    result['source'] = 'Home Assistant'
    return result

def trend_entities(config):
    if not enabled(config, 'home_assistant'):
        return {}
    mapping = config['home_assistant'].get('trend_entities')
    if not isinstance(mapping, dict):
        return {}
    return {
        key: mapping[key].strip()
        for key in ('temperature', 'power', 'aqi')
        if isinstance(mapping.get(key), str) and mapping[key].strip()
    }


def sensor_readings(config):
    entities = trend_entities(config)
    readings = {}
    for key, entity in entities.items():
        try:
            readings[key] = read_state(config, entity)
        except (OSError, ValueError):
            readings[key] = {'value': '—', 'unit': ''}
    return readings


def sensor_history(config):
    entities = trend_entities(config)
    if not entities:
        return {}
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=3)
    query = urlencode({
        'filter_entity_id': ','.join(entities.values()),
        'end_time': end.isoformat(),
        'minimal_response': '',
        'no_attributes': '',
    })
    rows = read(config, f'history/period/{start.isoformat()}?{query}')
    by_entity = {series[0].get('entity_id'): series for series in rows if series}
    series = {}
    for key, entity in entities.items():
        points = {}
        for row in by_entity.get(entity, []):
            timestamp = row.get('last_changed') or row.get('last_updated')
            if not timestamp:
                continue
            at = datetime.fromisoformat(timestamp)
            if at <= end:
                # The recorder can return the state already active at the window start.
                points[max(start, at)] = numeric(row.get('state'))
        series[key] = [
            {'position': (at - start) / (end - start), 'value': value}
            for at, value in sorted(points.items())
        ]
    return series


def history(config):
    zone = ZoneInfo(config.get('timezone', 'UTC'))
    start = datetime.now(timezone.utc) - timedelta(hours=24)
    rows = read(config, 'history/period/' + start.isoformat() + '?' + urlencode({'filter_entity_id': require(config, 'home_assistant')['entities']['temperature'], 'minimal_response': '', 'no_attributes': ''}))
    points = []
    for row in rows[0] if rows else []:
        value = numeric(row.get('state'))
        at = row.get('last_changed') or row.get('last_updated')
        if value is not None and at:
            points.append({'value': value, 'time': at, 'label': datetime.fromisoformat(at).astimezone(zone).strftime('%H:%M')})
    # Bound wire size while preserving the temporal placement of readings.
    if len(points) > 100:
        points = [points[round(i * (len(points)-1)/99)] for i in range(100)]
    return {'points': points, 'source': 'Home Assistant recorder', 'unit': '°F'}


def rain_history(config):
    entity = require(config, 'home_assistant')['entities']['rain']
    current = read(config, 'states/' + entity)
    unit = current.get('attributes', {}).get('unit_of_measurement')
    factors = {'in/h': 1, 'mm/h': 1/25.4, 'in/d': 1/24, 'mm/d': 1/(25.4*24)}
    if unit not in factors:
        raise ValueError('Unsupported rain intensity unit')
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=24)
    rows = read(config, 'history/period/' + start.isoformat() + '?' + urlencode({'filter_entity_id': entity, 'minimal_response': '', 'no_attributes': ''}))
    samples = list(rows[0] if rows else [])
    samples.append(current)
    points = {}
    for row in samples:
        value = numeric(row.get('state'))
        timestamp = row.get('last_updated') or row.get('last_changed')
        if value is None or value < 0 or not timestamp:
            continue
        at = datetime.fromisoformat(timestamp.replace('Z','+00:00'))
        if at > now:
            continue
        # HA returns the state active at the start of the query, possibly with
        # an earlier original timestamp. Carry that state to the window start.
        at = max(start, at)
        points[at] = value * factors[unit]
    if not points:
        raise ValueError('Rain history unavailable')
    return dict(points=[dict(time=at.isoformat(),value=value) for at,value in sorted(points.items())], source='OpenWeatherMap via HA · recorded intensity', unit='in/h')
