
from backend.app.repositories.knowledge_repository import KnowledgeRepository


def test_add_knowledge(db_session, test_project):
    repository = KnowledgeRepository(db_session)

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    result = repository.add(knowledge_data)

    assert result.id is not None
    assert result.project_id == test_project.id
    assert result.title == "Invoice duplicate validation"
    assert result.technology == "Python"


def test_get_knowledge_by_id(db_session, test_project):
    repository = KnowledgeRepository(db_session)

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    created_record = repository.add(knowledge_data)

    result = repository.get_by_id(created_record.id)

    assert result is not None
    assert result.id == created_record.id
    assert result.title == created_record.title


def test_get_non_existing_knowledge(db_session):
    repository = KnowledgeRepository(db_session)

    result = repository.get_by_id(999999)

    assert result is None


def test_soft_delete_knowledge(db_session, test_project):
    repository = KnowledgeRepository(db_session)

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    created_record = repository.add(knowledge_data)

    result = repository.soft_delete(
        created_record.id,
        "test-user",
    )

    assert result is True
    assert repository.get_by_id(created_record.id) is None


def test_get_all_excludes_deleted_records(db_session, test_project):
    repository = KnowledgeRepository(db_session)

    knowledge_data = {
        "project_id": test_project.id,
        "title": "Invoice duplicate validation",
        "technology": "Python",
        "module": "Invoice Processing",
        "problem": "Duplicate invoices were being submitted",
        "solution": "Added duplicate invoice validation",
    }

    created_record = repository.add(knowledge_data)

    repository.soft_delete(created_record.id, "test-user")

    result = repository.get_all()

    assert all(record.id != created_record.id for record in result)
