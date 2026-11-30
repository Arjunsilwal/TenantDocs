from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ProjectRole(BaseModel):
    project_id: int
    name: str
    role: str


class Me(BaseModel):
    id: int
    email: str
    is_superadmin: bool
    projects: list[ProjectRole]


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ProjectOut(BaseModel):
    id: int
    name: str


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    is_superadmin: bool = False


class UserOut(BaseModel):
    id: int
    email: str
    is_superadmin: bool


class MemberAdd(BaseModel):
    email: str
    role: Literal["admin", "member"] = "member"


class MemberOut(BaseModel):
    user_id: int
    project_id: int
    role: str


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    filename: str
    content_type: str
    size_bytes: int
    status: str
    error: str | None
    num_chunks: int


class QueryRequest(BaseModel):
    # No project_id here on purpose: the project always comes from the URL and the
    # membership check. Any extra field a client sends is ignored.
    question: str = Field(min_length=1, max_length=2000)


class Source(BaseModel):
    index: int
    filename: str
    page: int | None
    section: str | None
    document_id: int


class QueryResponse(BaseModel):
    answer: str
    found: bool
    sources: list[Source]
