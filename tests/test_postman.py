import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "postman"


def test_postman_matches_openapi(api_client):
    paths = api_client.get("/schema?format=json").json()["paths"]
    expected = {
        (method.upper(), path)
        for path, operations in paths.items()
        for method in operations
        if method in {"post", "get", "put", "patch", "delete"}
    }
    collection = json.loads(
        (ROOT / "Ahoum.postman_collection.json").read_text(encoding="utf-8")
    )
    covered = set()
    for folder in collection["item"]:
        for item in folder["item"]:
            assert any(e["listen"] == "test" for e in item["event"])
            request = item["request"]
            url = request["url"]
            if url["host"] == ["{{mailpit}}"]:
                assert url["path"] == ["api", "v1", "search"]
                continue
            assert url["host"] == ["{{baseUrl}}"]
            route = "/" + "/".join(url["path"]).replace("{{eventId}}", "{id}")
            covered.add((request["method"], route))
    assert expected == covered


def test_postman_environment_has_only_local_defaults():
    env = json.loads(
        (ROOT / "Local.postman_environment.json").read_text(encoding="utf-8")
    )
    values = {v["key"]: v["value"] for v in env["values"] if v["enabled"]}
    assert {k: v for k, v in values.items() if v} == {
        "baseUrl": "http://127.0.0.1:8000",
        "mailpit": "http://127.0.0.1:8025",
    }
    collection = (ROOT / "Ahoum.postman_collection.json").read_text(encoding="utf-8")
    assert set(re.findall(r"\{\{(\w+)\}\}", collection)) <= values.keys()
