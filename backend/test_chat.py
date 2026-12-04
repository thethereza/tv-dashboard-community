import pytest
from fastapi.testclient import TestClient
import app
import chat

client = TestClient(app.app)
headers = {'Authorization': 'Bearer ' + app.TOKEN}

@pytest.fixture(autouse=True)
def reset_cache(monkeypatch):
    monkeypatch.setattr(chat, 'configuration', lambda: {'openclaw_chat': {'enabled': True}})
    monkeypatch.setattr(chat, 'history_cache', None)
    monkeypatch.setattr(chat, 'history_at', 0.0)

def test_chat_requires_auth():
    assert client.get('/chat').status_code == 401
    assert client.post('/chat/stop').status_code == 401

def test_history_projects_display_text(monkeypatch):
    monkeypatch.setattr(chat, 'rpc', lambda *args: {'messages': [{'role': 'assistant', 'content': [{'type': 'thinking', 'text': 'private'}, {'type': 'text', 'text': 'Hello'}]}, {'role': 'toolResult', 'content': 'secret'}], 'sessionInfo': {'hasActiveRun': True}})
    assert client.get('/chat', headers=headers).json() == {'messages': [{'role': 'assistant', 'text': 'Hello'}], 'working': True}

def test_send_retains_request_identity(monkeypatch):
    calls=[]
    monkeypatch.setattr(chat, 'rpc', lambda method, params: calls.append((method,params)) or {'runId': 'one'})
    for _ in range(2):
        assert client.post('/chat/send', headers=headers, json={'message':'Hello','request_id':'same'}).status_code == 200
    assert all(p['sessionKey'] == chat.SESSION and p['idempotencyKey'] == 'same' and p['deliver'] is False for _,p in calls)
    assert client.post('/chat/send', headers=headers,json={'message':' ','request_id':'empty'}).status_code == 400

def test_gateway_failure_is_sanitized(monkeypatch):
    monkeypatch.setattr(chat.subprocess,'run',lambda *a,**k: (_ for _ in ()).throw(OSError('secret')))
    response=client.get('/chat',headers=headers)
    assert response.status_code==503
    assert 'secret' not in response.text
