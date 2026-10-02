"""Create the requested immutable Bhopal bounding-box dataset from its saved search result."""
from copy import deepcopy

from sqlalchemy import select

from app.core.database import get_sync_session_factory
from app.models import Dataset, Job, Project
from app.services.dataset_utils import dates, identity, PREPROCESSING
from app.services.city_cog import VERSION


def main():
    with get_sync_session_factory()() as session:
        previous = session.get(Dataset, "997e36c5-c8b2-462d-8dc7-6c9b36361f73")
        if not previous:
            raise RuntimeError("Saved Bhopal city-search bounding box is missing")
        request = deepcopy(previous.request)
        request["interval"] = dates("2023-09-29", "2026-09-29")
        request["format"] = VERSION
        request["preprocessing"] = PREPROCESSING | {"version": VERSION, "tiff_bands": ["B02", "B03", "B04", "B08", "B11", "B12", "SCL"]}
        existing = session.scalars(select(Dataset).where(Dataset.project_id == previous.project_id)).all()
        for dataset in existing:
            if identity(dataset.request) == identity(request):
                print(dataset.id)
                return
        project = session.get(Project, previous.project_id)
        dataset = Dataset(project_id=previous.project_id, name="Bhopal city-search bbox · 2023–2026 · 7-band COG", request=request, state="planning")
        session.add(dataset); session.flush()
        job = Job(requested_by=project.owner_id, kind="dataset_plan", target_id=dataset.id,
                  state="queued", stage="queued", progress=0)
        session.add(job); session.commit()
        print(dataset.id, job.id)


if __name__ == "__main__":
    main()
