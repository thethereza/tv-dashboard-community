"""Private OpenClaw adapter. Gateway credentials stay in its service account."""
import json
try:
    from .integrations import require
except ImportError:
    from integrations import require
try:
    from .providers import configuration
except ImportError:
    from providers import configuration
import subprocess
import threading
import time
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

SESSION = 'agent:main:tv-dashboard'
router = APIRouter()
lock = threading.Lock()
history_lock = threading.Lock()
history_cache = None
history_at = 0.0

def rpc(method, params):
    try:
        settings = require(configuration(), 'openclaw_chat')
        result = subprocess.run([settings.get('executable', 'openclaw'), 'gateway', 'call', method, '--params', json.dumps(params), '--json'], capture_output=True, text=True, timeout=25)
        if result.returncode:
            raise ValueError('Gateway unavailable')
        return json.loads(result.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired):
        raise HTTPException(503, 'OpenClaw unavailable; retry after reconnecting')

class Send(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    request_id: str = Field(min_length=1, max_length=100)

def authorize(value):
    try:
        from .app import check
    except ImportError:
        from app import check
    check(value)
    if not (configuration() or {}).get("openclaw_chat", {}).get("enabled") is True:
        raise HTTPException(404, "OpenClaw chat is disabled")

@router.get('/chat')
def history(authorization: str = Header(default='')):
    authorize(authorization)
    global history_cache, history_at
    with history_lock:
        if history_cache is not None and time.monotonic() - history_at < 10:
            result = history_cache
        else:
            result = rpc('chat.history', {'sessionKey': SESSION, 'limit': 50})
            history_cache, history_at = result, time.monotonic()
    messages = []
    for row in result.get('messages', []):
        if row.get('role') not in ('user', 'assistant'):
            continue
        content = row.get('content', '')
        text = content if isinstance(content, str) else '\n'.join(x.get('text', '') for x in content if x.get('type') == 'text')
        if text:
            messages.append({'role': row['role'], 'text': text})
    return {'messages': messages, 'working': result.get('sessionInfo', {}).get('hasActiveRun', False)}

@router.post('/chat/send')
def send(body: Send, authorization: str = Header(default='')):
    authorize(authorization)
    if not body.message.strip():
        raise HTTPException(400, 'Enter a message')
    with lock:
        return rpc('chat.send', {'sessionKey': SESSION, 'message': body.message, 'idempotencyKey': body.request_id, 'deliver': False})

@router.post('/chat/stop')
def stop(authorization: str = Header(default='')):
    authorize(authorization)
    return rpc('chat.abort', {'sessionKey': SESSION})
