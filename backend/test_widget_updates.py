"""Refresh isolation and privacy are invariants, not screenshot details."""
import asyncio
import threading
import os
os.environ.setdefault("DASHBOARD_TOKEN", "test-only-token")
os.environ.setdefault("DASHBOARD_CONTENT_CONFIG", "/tmp/tv-dashboard-test-unconfigured.json")
from fastapi.testclient import TestClient
import app as server
from refreshing import provider_loop

client=TestClient(server.app)
headers={'Authorization':'Bearer '+server.TOKEN}


def test_widget_patch_auth_and_allowed_groups():
    assert client.get('/widgets?groups=music').status_code==401
    assert client.get('/widgets?groups=unknown',headers=headers).status_code==400
    assert client.get('/widgets?groups=music&screen_id=bad',headers=headers).status_code==400


def test_music_patch_does_not_refresh_other_boxes():
    response=client.get('/widgets?groups=music',headers=headers)
    assert response.status_code==200
    data=response.json()
    assert [p['id'] for p in data['panels']]==['music','music.controls']
    assert data['header']=={} and data['data_updates']=={}
    assert 'open_url' not in data and 'dismiss' not in data


def test_email_patch_requires_explicit_reveal(monkeypatch):
    monkeypatch.setattr(server, "configuration", lambda: {"important_email": {"enabled": True}})
    data=client.get('/widgets?groups=emails',headers=headers).json()
    assert data['panels']==[]
    data=client.get('/widgets?groups=emails',headers={**headers,'X-Dashboard-Private':'email'}).json()
    assert [p['id'] for p in data['panels']]==['email']


def test_screensaver_email_patch_limits_the_private_list_to_seven_days(monkeypatch):
    monkeypatch.setattr(server, "configuration", lambda: {"important_email": {"enabled": True}})
    from datetime import datetime, timedelta, timezone
    from protocol import Panel, Screen, Theme

    now = datetime.now(timezone.utc)
    rows = [{'key': key, 'date': (now - timedelta(days=age)).isoformat()}
            for key, age in [('recent', 2), ('old', 8), ('future', -1)]]
    rows.append({'key': 'unknown', 'date': 'invalid'})
    panel = Panel(id='email', title='Email', action_id='email',
                  data={'items': [{'key': row['key']} for row in rows], 'status': 'ready'})
    monkeypatch.setattr(server, 'get_screen', lambda **kwargs: server.privacy_document(
        Screen(id='home', title='Home', theme=Theme(), panels=[panel]),
        kwargs['x_dashboard_private'] == 'email'))
    original_get = server.content.get
    monkeypatch.setattr(server.content, 'get', lambda name: {'state': 'ready', 'data': {'items': rows}}
                        if name == 'emails' else original_get(name))
    url = '/widgets?groups=emails'
    private = headers | {'X-Dashboard-Private': 'email'}
    assert client.get(url+'&screensaver_email=true', headers=headers).json()['panels'] == []
    filtered = client.get(url+'&screensaver_email=true', headers=private).json()['panels'][0]['data']
    assert filtered['items'] == [{'key': 'recent'}] and filtered['count'] == '1'
    assert len(client.get(url, headers=private).json()['panels'][0]['data']['items']) == 4


def test_environment_patch_does_not_replace_forecast(monkeypatch):
    from protocol import Screen,Panel,Theme
    doc=Screen(id='home',title='Home',theme=Theme(),panels=[Panel(id='weather',title='Weather',action_id='weather',data={'environment':{'temperature':{'value':'70'}},'environment_status':'ready','forecast':['unchanged']})])
    monkeypatch.setattr(server,'get_screen',lambda **kwargs:doc)
    result=client.get('/widgets?groups=environment',headers=headers).json()
    assert result['panels']==[]
    assert result['data_updates']=={'weather':{'environment':{'temperature':{'value':'70'}},'environment_status':'ready'}}


def test_slow_weather_cannot_delay_music_worker():
    async def scenario():
        weather_started=threading.Event();release=threading.Event();music_calls=[]
        class Cache:
            def refresh_one(self,name,config):
                if name=='weather':
                    weather_started.set();release.wait(2)
                else:
                    music_calls.append(name)
        cache=Cache();config=lambda:{'music_source':'mpd'}
        tasks=[asyncio.create_task(provider_loop('weather',10,cache,config,asyncio.Event())),asyncio.create_task(provider_loop('mpd',.02,cache,config,asyncio.Event()))]
        try:
            await asyncio.wait_for(asyncio.to_thread(weather_started.wait),1)
            for _ in range(30):
                if len(music_calls)>=3:break
                await asyncio.sleep(.01)
            assert len(music_calls)>=3
            assert not release.is_set()
        finally:
            release.set()
            for task in tasks:task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
    asyncio.run(scenario())


def test_optional_sensor_widget_updates_readings_and_history_independently(monkeypatch):
    import live_screen

    config = {}
    monkeypatch.setattr(server, 'configuration', lambda: config)
    monkeypatch.setattr(live_screen, 'configuration', lambda: config)
    readings = {'power': {'value': '413', 'unit': 'W'}}
    history = {'power': [{'position': .5, 'value': 410}]}
    snapshots = {'sensor_readings': readings, 'sensor_history': history}
    original_get = server.content.get

    def snapshot(name):
        if name in snapshots:
            return {'state': 'ready', 'data': snapshots[name]}
        return original_get(name)

    monkeypatch.setattr(server.content, 'get', snapshot)

    def updates(groups, screen_id='home'):
        response = client.get('/widgets', params={'groups': groups, 'screen_id': screen_id}, headers=headers)
        assert response.status_code == 200
        return response.json()['data_updates']

    def home_panels():
        return {panel['id']: panel for panel in client.get('/screen', headers=headers).json()['panels']}

    assert 'sensors' not in home_panels()
    assert updates('sensor_readings,sensor_history') == {}
    config['home_assistant'] = {'enabled': True, 'trend_entities': {'power': 'sensor.demo_power'}}
    panel = home_panels()['sensors']
    assert (panel['type'], panel['region'], panel['height']) == ('sensor_trends', 'rail', 108)
    assert panel['data']['sensor_keys'] == ['power']
    assert updates('music') == {}
    assert updates('sensor_readings', 'weather') == {}
    assert updates('sensor_readings') == {'sensors': {'sensor_readings': readings}}
    assert updates('sensor_history') == {'sensors': {'sensor_history': history, 'sensor_history_status': 'ready'}}
