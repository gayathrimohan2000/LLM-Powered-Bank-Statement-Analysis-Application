"""Test configuration: a dedicated PostgreSQL database migrated with Alembic (so migrations are tested
too), Celery in eager mode (tasks run in-process), and the test-only FakeLLM."""
import os
import shutil
import tempfile
from pathlib import Path

base_url = os.environ.get("DATABASE_URL", "postgresql+psycopg://bsa:bsa@localhost:5432/bsa")
TEST_DB = "bsa_test"
os.environ["DATABASE_URL"] = base_url.rsplit("/", 1)[0] + "/" + TEST_DB
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"
os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="bsa-test-")
os.environ.setdefault("SECRET_KEY", "test-secret-key-test-secret-key-0123456789")
os.environ.setdefault("ENCRYPTION_KEY", "kZr6cS3m0vXyqv1o2gWv4v3hJ3S5x6b9QF2bq3s7T0E=")
os.environ.setdefault("FINGERPRINT_KEY", "test-fingerprint-key")
os.environ["ALLOW_REGISTRATION"] = "true"
os.environ["ENVIRONMENT"] = "test"
# a Redis database of its own, so login-throttle counters never touch (or leak into) the running application
os.environ["REDIS_URL"] = os.environ.get("REDIS_URL", "redis://localhost:6379/0").rsplit("/", 1)[0] + "/15"

import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

SAMPLES = Path(os.environ.get("SAMPLES_DIR", "/samples"))


def _admin_dsn():
    return base_url.replace("postgresql+psycopg://", "postgresql://").rsplit("/", 1)[0] + "/postgres"


def pytest_sessionstart(session):
    try:
        import redis
        redis.Redis.from_url(os.environ["REDIS_URL"], socket_timeout=2).flushdb()
    except Exception:  # noqa: BLE001 - without Redis the throttle falls back to memory
        pass
    with psycopg.connect(_admin_dsn(), autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {TEST_DB}")
    cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    command.upgrade(cfg, "head")


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(os.environ["STORAGE_DIR"], ignore_errors=True)


@pytest.fixture(scope="session")
def fake_llm():
    from app.services.llm.client import set_llm_factory
    from tests.fake_llm import FakeLLM
    llm = FakeLLM()
    set_llm_factory(lambda cfg: llm)
    yield llm
    set_llm_factory(None)


@pytest.fixture(scope="session")
def client(fake_llm):
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


@pytest.fixture
def db():
    from app.db.session import SessionLocal
    s = SessionLocal()
    yield s
    s.close()


class Api:
    """Small helper bound to one user + workspace + (optionally) one case."""

    def __init__(self, client, token, workspace_id, case_id=None):
        self.c, self.token, self.ws, self.case = client, token, workspace_id, case_id

    @property
    def h(self):
        h = {"Authorization": f"Bearer {self.token}", "X-Workspace-ID": str(self.ws)}
        if self.case:
            h["X-Case-ID"] = str(self.case)
        return h

    def new_case(self, name: str, description: str | None = None) -> str:
        r = self.c.post("/api/cases", headers=self.h, json={"name": name, "description": description})
        assert r.status_code == 201, r.text
        return r.json()["case_id"]

    def in_case(self, case_id) -> "Api":
        """Same user and workspace, bound to another case."""
        return Api(self.c, self.token, self.ws, case_id)

    def get(self, url, **kw):
        return self.c.get(f"/api{url}", headers=self.h, **kw)

    def post(self, url, **kw):
        return self.c.post(f"/api{url}", headers=self.h, **kw)

    def put(self, url, **kw):
        return self.c.put(f"/api{url}", headers=self.h, **kw)

    def patch(self, url, **kw):
        return self.c.patch(f"/api{url}", headers=self.h, **kw)

    def delete(self, url, **kw):
        return self.c.delete(f"/api{url}", headers=self.h, **kw)

    def upload(self, *names):
        files = [("files", (n, (SAMPLES / n).read_bytes())) for n in names]
        r = self.post("/files/upload", files=files)
        assert r.status_code == 201, r.text
        return r.json()


_counter = {"n": 0}


def new_api(client, name="user", with_case: bool = True) -> Api:
    _counter["n"] += 1
    r = client.post("/api/auth/register", json={"email": f"{name}{_counter['n']}@example.com", "full_name": name.title(),
                                                "password": "correct-horse-battery", "workspace_name": f"{name} ws"})
    assert r.status_code == 201, r.text
    body = r.json()
    api = Api(client, body["access_token"], body["workspaces"][0]["workspace_id"])
    if with_case:
        api.case = api.new_case(f"{name} case")
    return api


@pytest.fixture
def api(client):
    return new_api(client)
