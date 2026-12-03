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


class SignupRequest(BaseModel):
    """Public sign-up: creates the person, their company (a project) and makes them its admin."""

    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    company_name: str = Field(min_length=1, max_length=200)


class MemberCreate(BaseModel):
    """A company admin creating a login for a new person inside their own company."""

    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)


class MemberListItem(BaseModel):
    user_id: int
    email: str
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


class ModelOption(BaseModel):
    id: str
    label: str


class ProjectSettings(BaseModel):
    llm_model: str  # the model in effect (the company's choice, else the server default)
    is_default: bool
    available_models: list[ModelOption]


class ProjectSettingsUpdate(BaseModel):
    llm_model: str
