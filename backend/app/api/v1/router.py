"""
Aggregates all /api/v1 routes.

Future routers (analyses, jobs, results, reviews, provenance, exports)
should be created as sibling modules and included here, keeping
main.py untouched as the API surface grows.
"""

from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.api.v1.auth import router as auth_router
from app.api.v1.projects import router as projects_router
from app.api.v1.imagery import router as imagery_router
from app.api.v1.analysis import router as analysis_router
from app.api.v1.tiles import router as tiles_router
from app.api.v1.semantic import router as semantic_router
from app.api.v1.reference import router as reference_router
from app.api.v1.evaluation import router as evaluation_router
from app.api.v1.exports import router as exports_router
from app.api.v1.highres import router as highres_router
from app.api.v1.paired_change import router as paired_change_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(projects_router)
api_router.include_router(imagery_router)
api_router.include_router(analysis_router)
api_router.include_router(tiles_router)
api_router.include_router(semantic_router)
api_router.include_router(reference_router)
api_router.include_router(evaluation_router)
api_router.include_router(exports_router)
api_router.include_router(highres_router)
api_router.include_router(paired_change_router)
