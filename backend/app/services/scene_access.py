from sqlalchemy import select, or_
from app.models import Scene, Project, ProjectReviewer
from app.core.errors import NotFoundError


def visible_scenes(user_id):
    projects = select(Project.id).where(Project.owner_id == user_id)
    reviews = select(ProjectReviewer.project_id).where(ProjectReviewer.user_id == user_id)
    return or_(Scene.project_id.is_(None), Scene.project_id.in_(projects), Scene.project_id.in_(reviews))


def require_scene(session, scene_id, user):
    scene = session.scalar(select(Scene).where(Scene.id == scene_id, visible_scenes(user.id)))
    if not scene:
        raise NotFoundError("Scene not found")
    return scene
