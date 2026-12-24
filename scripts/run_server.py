# -*- coding: utf-8 -*-
"""启动 SiteAudit Local：HTTP 8000 + 自签名 HTTPS 8443。

用法：python scripts/run_server.py [--http-port 8000] [--https-port 8443] [--no-https] [--no-browser]
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.server_runner import main  # noqa: E402

if __name__ == "__main__":
    main()
