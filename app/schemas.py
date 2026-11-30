from pydantic import BaseModel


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
