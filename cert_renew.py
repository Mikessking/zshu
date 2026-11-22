#!/usr/bin/env python3
"""兼容 shim：证书续期实现已迁移到 core/network/providers/cert_renew.py。"""

import sys

from core.network.providers.cert_renew import *  # noqa: F401,F403
from core.network.providers.cert_renew import main

if __name__ == "__main__":
    sys.exit(main())
