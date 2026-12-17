from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.project import Project


class ProjectRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_active_id_by_name(self, project_name: str) -> int | None:
        statement = select(Project.id).where(
            Project.name == project_name,
            Project.is_deleted.is_(False),
        )
        return self.db.scalar(statement)

    def is_active(self, project_id: int) -> bool:
        return (
            self.db.scalar(
                select(Project.id).where(
                    Project.id == project_id, Project.is_deleted.is_(False)
                )
            )
            is not None
        )

    def active_name_ids(self) -> dict[str, int]:
        """``{name: id}`` of every active project."""

        rows = self.db.execute(
            select(Project.name, Project.id).where(
                Project.is_deleted.is_(False)
            )
        )
        return {name: project_id for name, project_id in rows}

    def add(self, name: str, description: str | None = None) -> Project:
        project = Project(name=name, description=description)
        self.db.add(project)
        self.db.flush()
        return project
