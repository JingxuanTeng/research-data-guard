"""API v1 路由聚合"""
from fastapi import APIRouter
from app.api.v1 import auth, projects, datasets, imports, quality, versions, repairs, experiments, lineage, audit, stats, ai

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(datasets.router)
api_router.include_router(imports.router)
api_router.include_router(quality.router)
api_router.include_router(versions.router)
api_router.include_router(repairs.router)
api_router.include_router(experiments.router)
api_router.include_router(lineage.router)
api_router.include_router(audit.router)
api_router.include_router(stats.router)
api_router.include_router(ai.router)
