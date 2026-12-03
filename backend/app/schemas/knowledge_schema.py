
from pydantic import BaseModel, ConfigDict, Field


class CreateKnowledgeRequest(BaseModel):
    title: str = Field(
        ...,
        min_length=5,
        max_length=150,
        description="Title of the engineering implementation"
    )

    technology: str = Field(
        ...,
        min_length=2,
        max_length=50
    )

    module: str = Field(
        ...,
        min_length=2,
        max_length=100
    )

    problem: str = Field(
        ...,
        min_length=10
    )

    solution: str = Field(
        ...,
        min_length=10
    )


class KnowledgeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    technology: str
    module: str
    problem: str
    solution: str


class UpdateKnowledgeRequest(BaseModel):
    title: str = Field(..., min_length=5, max_length=150)
    technology: str = Field(..., min_length=2, max_length=50)
    module: str = Field(..., min_length=2, max_length=100)
    problem: str = Field(..., min_length=10)
    solution: str = Field(..., min_length=10)
