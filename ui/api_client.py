"""Thin client for the TenantDocs API. The UI uses only this: it has no database access and
no special privileges, just the user's own token."""
import httpx


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


class ApiClient:
    def __init__(self, http: httpx.Client, token: str | None = None):
        self.http = http
        self.token = token

    def _request(self, method: str, path: str, **kwargs):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            response = self.http.request(method, path, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiError(0, f"Cannot reach the API ({type(exc).__name__})") from exc
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            if isinstance(detail, list):  # FastAPI validation errors
                detail = "; ".join(str(d.get("msg", d)) for d in detail)
            raise ApiError(response.status_code, str(detail))
        return response.json() if response.content else None

    def login(self, email: str, password: str) -> str:
        data = self._request("POST", "/auth/login", data={"username": email, "password": password})
        self.token = data["access_token"]
        return self.token

    def signup(self, email: str, password: str, company_name: str) -> str:
        data = self._request(
            "POST",
            "/auth/signup",
            json={"email": email, "password": password, "company_name": company_name},
        )
        self.token = data["access_token"]
        return self.token

    def list_members(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/members")

    def create_user(self, project_id: int, email: str, password: str) -> dict:
        return self._request(
            "POST", f"/projects/{project_id}/users", json={"email": email, "password": password}
        )

    def get_settings(self, project_id: int) -> dict:
        return self._request("GET", f"/projects/{project_id}/settings")

    def update_settings(
        self, project_id: int, provider: str, llm_model: str, api_key: str | None = None
    ) -> dict:
        return self._request(
            "PUT",
            f"/projects/{project_id}/settings",
            json={"provider": provider, "llm_model": llm_model, "api_key": api_key},
        )

    def set_model(self, project_id: int, llm_model: str) -> dict:
        """Platform default Claude with the given model."""
        return self.update_settings(project_id, "default", llm_model)

    def test_settings(
        self, project_id: int, provider: str, llm_model: str, api_key: str | None = None
    ) -> dict:
        return self._request(
            "POST",
            f"/projects/{project_id}/settings/test",
            json={"provider": provider, "llm_model": llm_model, "api_key": api_key},
        )

    def me(self) -> dict:
        return self._request("GET", "/auth/me")

    def query(self, project_id: int, question: str) -> dict:
        return self._request("POST", f"/projects/{project_id}/query", json={"question": question})

    def list_documents(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/documents")

    def upload_document(self, project_id: int, filename: str, data: bytes) -> dict:
        return self._request(
            "POST", f"/projects/{project_id}/documents", files={"file": (filename, data)}
        )

    def delete_document(self, project_id: int, document_id: int) -> None:
        self._request("DELETE", f"/projects/{project_id}/documents/{document_id}")
