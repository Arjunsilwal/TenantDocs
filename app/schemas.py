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


class ProviderOption(BaseModel):
    id: str
    label: str
    models: list[str]  # suggestions; with your own key any model your key supports works


class ProjectSettings(BaseModel):
    provider: str  # "default" (the platform's Claude) or "anthropic" | "openai" | "gemini"
    llm_model: str  # the model in effect (the company's choice, else the server default)
    is_default: bool  # True = nothing chosen yet, using the platform default model
    has_own_key: bool
    key_hint: str | None  # "…1234": the only part of a key that is ever shown
    available_models: list[ModelOption]  # models offered on the platform's key
    providers: list[ProviderOption]  # providers usable with your own key


class ProjectSettingsUpdate(BaseModel):
    # api_key has no length rule on purpose: validation errors echo the offending input,
    # and a key must never be echoed back.
    provider: str = "default"
    llm_model: str = ""
    api_key: str | None = None


class ConnectionResult(BaseModel):
    ok: bool
    message: str
