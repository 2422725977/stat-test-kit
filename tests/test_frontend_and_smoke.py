import re
from fastapi.testclient import TestClient
from server.config import Settings
from server.main import create_app


def test_root_serves_offline_html_with_local_vendors(tmp_path):
    app = create_app(Settings(db_path=str(tmp_path / "web.db"), secret_key="smoke-secret-key-32-bytes-long!!"))
    client = TestClient(app)

    r = client.get("/")
    assert r.status_code == 200 and "stat-test-kit" in r.text
    # Zero external CDN script/stylesheet tags
    assert not re.search(r"<(script|link)[^>]+(src|href)=[\"']https?://", r.text, re.I)

    assert client.get("/vendor/plotly-basic.min.js").status_code == 200
    assert client.get("/vendor/katex.min.js").status_code == 200
    assert client.get("/vendor/katex.min.css").status_code == 200
    assert client.get("/api/v1/health").json()["status"] == "ok"
    assert len(client.get("/api/v1/examples").json()) >= 5
