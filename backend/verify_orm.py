
from sqlalchemy import select

from backend.app.core.database import SessionLocal
from backend.app.models.implementation_record import ImplementationRecord
from backend.app.models.project import Project


def verify_orm_queries():
    with SessionLocal() as db:

        # Retrieve all active projects.
        project_query = select(Project).where(
            Project.is_deleted == False  # noqa: E712 (SQL expression)
        )

        projects = db.scalars(project_query).all()

        print("\nPROJECTS")
        print("-" * 40)

        for project in projects:
            print(f"ID: {project.id}")
            print(f"Name: {project.name}")
            print(f"Description: {project.description}")
            print()

        # Retrieve all active implementation records.
        record_query = select(ImplementationRecord).where(
            ImplementationRecord.is_deleted == False  # noqa: E712 (SQL expression)
        )

        records = db.scalars(record_query).all()

        print("\nIMPLEMENTATION RECORDS")
        print("-" * 40)

        for record in records:
            print(f"ID: {record.id}")
            print(f"Project ID: {record.project_id}")
            print(f"Title: {record.title}")
            print(f"Technology: {record.technology}")
            print(f"Module: {record.module}")
            print(f"Problem: {record.problem}")
            print(f"Solution: {record.solution}")
            print()


if __name__ == "__main__":
    verify_orm_queries()
