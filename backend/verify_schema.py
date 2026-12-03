
from sqlalchemy import inspect

from backend.app.core.database import Base, engine
from backend.app.models.project import Project
from backend.app.models.implementation_record import ImplementationRecord


def verify_schema():
    inspector = inspect(engine)

    models = [Project, ImplementationRecord]

    for model in models:
        table_name = model.__tablename__

        print(f"\n{'=' * 50}")
        print(f"Table: {table_name}")
        print(f"{'=' * 50}")

        # Columns defined in the SQLAlchemy model
        model_columns = set(model.__table__.columns.keys())

        # Columns actually present in PostgreSQL
        database_columns = {
            column["name"]
            for column in inspector.get_columns(table_name)
        }

        print("\nORM columns:")
        for column in sorted(model_columns):
            print(f"  - {column}")

        print("\nDatabase columns:")
        for column in sorted(database_columns):
            print(f"  - {column}")

        missing_in_database = model_columns - database_columns
        missing_in_model = database_columns - model_columns

        print("\nVerification result:")

        if not missing_in_database and not missing_in_model:
            print("  SUCCESS: Column names match!")
        else:
            if missing_in_database:
                print("  Missing in database:", missing_in_database)

            if missing_in_model:
                print("  Missing in ORM model:", missing_in_model)

        print("\nForeign keys:")
        for fk in inspector.get_foreign_keys(table_name):
            print(
                f"  - {fk['constrained_columns']} -> "
                f"{fk['referred_table']}.{fk['referred_columns']}"
            )

        print("\nUnique constraints:")
        for constraint in inspector.get_unique_constraints(table_name):
            print(
                f"  - {constraint['name']}: "
                f"{constraint['column_names']}"
            )

        print("\nCheck constraints:")
        for constraint in inspector.get_check_constraints(table_name):
            print(f"  - {constraint['name']}")


if __name__ == "__main__":
    verify_schema()
