"""业务路由汇总：固定取证路由先注册，通用资源路由后注册以免动态路径抢先匹配。"""
from __future__ import annotations

from app.routers import attribution, resource

ROUTERS = [attribution, resource]
