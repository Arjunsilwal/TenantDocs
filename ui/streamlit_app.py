"""TenantDocs UI: log in, pick a project, chat with sources. Admins also manage documents.

Everything here goes through the API with the user's own token, so every rule is enforced
by the API and the database, not by this page.
"""
import os
import sys
from pathlib import Path

import httpx
import streamlit as st

sys.path.append(str(Path(__file__).parent))
from api_client import ApiClient, ApiError  # noqa: E402

API_URL = os.environ.get("API_URL", "http://localhost:8000")
STATUS_ICON = {"processing": "🟡 processing", "ready": "🟢 ready", "failed": "🔴 failed"}

st.set_page_config(page_title="TenantDocs", page_icon="📄", layout="wide")


def client() -> ApiClient:
    # One token per browser session (st.session_state is per session), so two windows
    # logged in as different people never share anything.
    return ApiClient(httpx.Client(base_url=API_URL, timeout=120), st.session_state.get("token"))


def logout(message: str | None = None) -> None:
    st.session_state.clear()
    if message:
        st.session_state["flash"] = message
    st.rerun()


def show_login() -> None:
    st.title("📄 TenantDocs")
    if flash := st.session_state.pop("flash", None):
        st.warning(flash)
    login_tab, signup_tab = st.tabs(["Log in", "Sign up as a company admin"])
    with login_tab, st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Log in", type="primary"):
            try:
                api = client()
                token = api.login(email, password)
                st.session_state["token"] = token
                st.session_state["me"] = api.me()
                st.rerun()
            except ApiError as exc:
                st.error("Incorrect email or password." if exc.status == 401 else exc.detail)
    with signup_tab:
        st.caption(
            "Create your company's own private workspace. You become its admin, upload "
            "your own documents and add your own users. Nobody outside it can see them."
        )
        with st.form("signup"):
            company = st.text_input("Company name")
            s_email = st.text_input("Your email")
            s_password = st.text_input("Password (8+ characters)", type="password")
            if st.form_submit_button("Create company account", type="primary"):
                try:
                    api = client()
                    st.session_state["token"] = api.signup(s_email, s_password, company)
                    st.session_state["me"] = api.me()
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.detail)


def api_call(fn, *args):
    """Run an API call; an expired/invalid token sends the user back to the login page."""
    try:
        return fn(*args)
    except ApiError as exc:
        if exc.status == 401:
            logout("Your session expired. Please log in again.")
        raise


def render_sources(sources: list[dict]) -> None:
    with st.expander(f"Sources ({len(sources)})"):
        for s in sources:
            page = f", page {s['page']}" if s.get("page") else ""
            section = f" · {s['section']}" if s.get("section") else ""
            st.markdown(f"**[{s['index']}]** `{s['filename']}`{page}{section}")


def show_chat(project: dict) -> None:
    key = f"history_{project['project_id']}"
    history = st.session_state.setdefault(key, [])
    for msg in history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("sources"):
                render_sources(msg["sources"])

    if question := st.chat_input(f"Ask about {project['name']}'s documents"):
        history.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            try:
                with st.spinner("Searching documents..."):
                    result = api_call(client().query, project["project_id"], question)
                st.markdown(result["answer"])
                if result["found"]:
                    render_sources(result["sources"])
                history.append({"role": "assistant", "content": result["answer"],
                                "sources": result["sources"] if result["found"] else []})
            except ApiError as exc:
                st.error(exc.detail)


def documents_table(project_id: int, polling: bool = False) -> None:
    """Lists the project's documents. While any is 'processing' the table re-runs itself
    every few seconds (see show_admin); once all are done it triggers one full rerun so
    polling stops."""
    try:
        docs = api_call(client().list_documents, project_id)
    except ApiError as exc:
        st.error(exc.detail)
        return
    if polling and not any(d["status"] == "processing" for d in docs):
        st.rerun()
    if not docs:
        st.info("No documents yet. Upload a PDF, Markdown or text file above.")
        return
    widths = [4, 2, 1.5, 1.5, 1.8]
    header = st.columns(widths)
    for col, title in zip(header, ["File", "Status", "Chunks", "Size", ""], strict=True):
        col.markdown(f"**{title}**")
    for d in docs:
        c = st.columns(widths)
        c[0].write(d["filename"])
        c[1].write(STATUS_ICON.get(d["status"], d["status"]))
        if d.get("error"):
            c[1].caption(d["error"])
        c[2].write(d["num_chunks"])
        c[3].write(f"{d['size_bytes'] / 1024:.1f} KB")
        if c[4].button("Delete", key=f"del_{d['id']}"):
            try:
                api_call(client().delete_document, project_id, d["id"])
                st.rerun()
            except ApiError as exc:
                st.error(exc.detail)


def show_admin(project: dict) -> None:
    pid = project["project_id"]
    uploaded = st.file_uploader("Upload a document", type=["pdf", "md", "txt"],
                                key=f"upload_{pid}_{st.session_state.get('upload_n', 0)}")
    if uploaded is not None and st.button("Upload", type="primary"):
        try:
            api_call(client().upload_document, pid, uploaded.name, uploaded.getvalue())
            st.session_state["upload_n"] = st.session_state.get("upload_n", 0) + 1  # reset widget
            st.rerun()
        except ApiError as exc:
            st.error(exc.detail)
    st.subheader("Documents")
    try:
        processing = any(
            d["status"] == "processing" for d in api_call(client().list_documents, pid)
        )
    except ApiError:
        processing = False
    # Only poll while something is processing, so the page is otherwise idle.
    table = st.fragment(documents_table, run_every="3s" if processing else None)
    table(pid, polling=processing)


def show_users(project: dict) -> None:
    """Admin: create logins inside this company and see who has access."""
    pid = project["project_id"]
    st.caption(f"People who can sign in to {project['name']} and ask questions.")
    with st.form(f"add_user_{pid}", clear_on_submit=True):
        email = st.text_input("New user's email")
        password = st.text_input("Temporary password (8+ characters)", type="password")
        if st.form_submit_button("Create user", type="primary"):
            try:
                api_call(client().create_user, pid, email, password)
                st.success(f"{email} can now log in with that password.")
            except ApiError as exc:
                st.error(exc.detail)
    try:
        members = api_call(client().list_members, pid)
    except ApiError as exc:
        st.error(exc.detail)
        return
    st.subheader(f"Users ({len(members)})")
    for m in members:
        st.write(f"{m['email']} — {m['role']}")


def show_settings(project: dict) -> None:
    """Admin: use the platform's Claude (default) or the company's own provider + API key."""
    pid = project["project_id"]
    try:
        current = api_call(client().get_settings, pid)
    except ApiError as exc:
        st.error(exc.detail)
        return

    use_own = st.radio(
        "Which AI answers your company's questions?",
        ["Platform default (Claude, included)", "My own API key (OpenAI, Gemini, Claude...)"],
        index=1 if current["provider"] != "default" else 0,
        key=f"mode_{pid}",
    ).startswith("My own")

    api_key = None
    if not use_own:
        labels = {m["id"]: m["label"] for m in current["available_models"]}
        ids = list(labels)
        provider = "default"
        model = st.selectbox(
            "Model", ids, format_func=labels.get, key=f"model_{pid}",
            index=ids.index(current["llm_model"]) if current["llm_model"] in ids else 0,
        )
    else:
        providers = {p["id"]: p for p in current["providers"]}
        pids = list(providers)
        provider = st.selectbox(
            "Provider", pids, format_func=lambda i: providers[i]["label"], key=f"prov_{pid}",
            index=pids.index(current["provider"]) if current["provider"] in pids else 0,
        )
        suggestions = providers[provider]["models"]
        choice = st.selectbox(
            "Model", [*suggestions, "Other (type a model name)"], key=f"pmodel_{pid}_{provider}",
            index=(suggestions.index(current["llm_model"])
                   if current["provider"] == provider and current["llm_model"] in suggestions
                   else 0),
        )
        model = (
            st.text_input("Model name", key=f"custom_{pid}_{provider}")
            if choice.startswith("Other") else choice
        )
        same = current["has_own_key"] and current["provider"] == provider
        api_key = st.text_input(
            "API key", type="password", key=f"key_{pid}_{provider}",
            placeholder=f"Saved ({current['key_hint']}). Leave empty to keep it."
            if same else "Paste your API key",
        ) or None
        st.caption(
            "Your key is stored encrypted and is never shown again. Pieces of your documents "
            "are sent to this provider to answer questions, and usage is billed to your account."
        )

    left, right, _ = st.columns([1.6, 1, 3])
    if left.button("Test connection", key=f"test_{pid}"):
        try:
            result = api_call(client().test_settings, pid, provider, model, api_key)
            (st.success if result["ok"] else st.error)(result["message"])
        except ApiError as exc:
            st.error(exc.detail)
    if right.button("Save", type="primary", key=f"save_{pid}"):
        try:
            saved = api_call(client().update_settings, pid, provider, model, api_key)
            where = "the platform's Claude" if saved["provider"] == "default" else saved["provider"]
            st.success(f"Saved. Now answering with {saved['llm_model']} via {where}.")
        except ApiError as exc:
            st.error(exc.detail)


def show_app() -> None:
    me = st.session_state["me"]
    projects = me["projects"]
    with st.sidebar:
        st.title("📄 TenantDocs")
        st.caption(f"Signed in as **{me['email']}**")
        if not projects:
            st.warning("You are not a member of any project yet.")
        else:
            labels = {p["project_id"]: f"{p['name']} ({p['role']})" for p in projects}
            chosen = st.selectbox("Project", list(labels), format_func=labels.get)
        if st.button("Log out"):
            logout()
    if not projects:
        st.info("Ask your company admin to add you, or sign up to create your own company.")
        return

    project = next(p for p in projects if p["project_id"] == chosen)
    st.header(project["name"])
    if project["role"] == "admin":
        chat_tab, docs_tab, users_tab, settings_tab = st.tabs(
            ["💬 Ask", "📁 Documents", "👥 Users", "⚙️ Settings"]
        )
        with chat_tab:
            show_chat(project)
        with docs_tab:
            show_admin(project)
        with users_tab:
            show_users(project)
        with settings_tab:
            show_settings(project)
    else:
        show_chat(project)


if "token" in st.session_state:
    show_app()
else:
    show_login()
