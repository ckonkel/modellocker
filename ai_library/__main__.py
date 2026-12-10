import logging
import os

import uvicorn

from .config import Settings
from .web import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
app = create_app(Settings.from_env())
uvicorn.run(app, host=os.environ.get("AI_LIBRARY_HOST", "0.0.0.0"), port=int(os.environ.get("AI_LIBRARY_PORT", "8080")),
            proxy_headers=True, forwarded_allow_ips="*")
