"""公网与网关核心子系统。

包含公网访问配置、TLS/证书续期/ESA 包装、防火墙与 DNS 检查。
平台已取消 Nginx 与内置反向代理，公网访问由 Python 服务直接监听。
所有网页端接口只读，修改入口固定在服务器本机的综合管理器。
"""

import json
from pathlib import Path


def admin_view_slugs() -> list:
    """从 core/network/manifest.json 读取只读管理视图列表。"""
    path = Path(__file__).resolve().parent / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        views = data.get("views") if isinstance(data.get("views"), list) else []
        slugs = [str(item.get("slug") or "") for item in views if isinstance(item, dict)]
        return [slug for slug in slugs if slug]
    except Exception:
        return []
