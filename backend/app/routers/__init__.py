"""业务路由汇总：固定路径的缺证办理路由先注册，避免被通用资源路由的动态段抢先匹配。"""
from __future__ import annotations

from app.routers import evidence, resource

ROUTERS = [evidence, resource]
