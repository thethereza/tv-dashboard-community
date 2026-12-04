"""Local demo runner; keeps the generated connection token out of process arguments."""

import os, secrets
from pathlib import Path
import uvicorn

root = Path(__file__).resolve().parents[1]
runtime = root / ".runtime"
runtime.mkdir(mode=0o700, exist_ok=True)
token_file = runtime / "token"
if not token_file.exists():
    fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_urlsafe(32))
os.environ["DASHBOARD_TOKEN"] = token_file.read_text().strip()
uvicorn.run("backend.app:app", host="0.0.0.0", port=8766)
