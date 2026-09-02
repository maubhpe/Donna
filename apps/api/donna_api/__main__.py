import os

import uvicorn

from donna_api.main import app
from donna_shared.config import ConfigError, listen_host, load_config


def main() -> None:
    try:
        cfg = load_config()
    except ConfigError:
        cfg = {}
    bind = listen_host(cfg)
    app_cfg = cfg.get("app") or {}
    port = int(os.environ.get("APP__API_PORT") or os.environ.get("PORT") or app_cfg.get("api_port") or 8080)
    log_level = str(os.environ.get("APP__LOG_LEVEL") or app_cfg.get("log_level") or "info")
    uvicorn.run(app, host=bind, port=port, log_level=log_level)


if __name__ == "__main__":
    main()
