"""业务路由汇总：分段平整度专属接口优先，通用资源路由兜底。"""
from app.routers import flatness, resource

ROUTERS = [flatness, resource]
