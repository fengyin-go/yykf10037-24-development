"""业务路由汇总：专项路由需注册在通用资源路由之前，避免被 /api/{module} 抢先匹配。"""
from __future__ import annotations

from app.routers import resource, cross_module, donation_recall

ROUTERS = [donation_recall, resource, cross_module]
