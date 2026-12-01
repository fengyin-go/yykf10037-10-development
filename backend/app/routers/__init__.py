"""业务路由汇总：入站核定 + 跨模块协同 + 通用资源路由。"""
from __future__ import annotations

from app.routers import cross_module, inbound, resource

# inbound 含 /api/inbound/... 固定前缀，需在通配的 /api/{module} 之前注册。
ROUTERS = [inbound, cross_module, resource]
