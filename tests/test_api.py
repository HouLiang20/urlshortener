from unittest.mock import Mock, patch

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def api():
    db = Mock()
    main.app.dependency_overrides[main.client] = lambda: db
    with TestClient(main.app, follow_redirects=False) as http:
        yield http, db
    main.app.dependency_overrides.clear()


def test_round_trip(api):
    http, db = api
    url = "https://example.org/page?q=abc"
    response = http.post("/api/shorten", json={"url": url})
    assert response.status_code == 201
    data = response.json()
    put = db.put_item.call_args.kwargs
    assert put["ConditionExpression"] == "attribute_not_exists(#key)"
    db.get_item.return_value = {"Item": put["Item"]}
    result = http.get("/" + data["short_code"])
    assert result.status_code == 302
    assert result.headers["location"] == url
    assert db.get_item.call_args.kwargs["Key"]["code"] == put["Item"]["code"]


def test_errors_and_health(api):
    http, db = api
    assert http.get("/health").status_code == 200
    assert http.post("/api/shorten", json={"url": "file:///tmp"}).status_code == 422
    db.get_item.return_value = {}
    assert http.get("/missing1").status_code == 404
    db.get_item.side_effect = ClientError({"Error": {"Code": "AccessDenied"}}, "GetItem")
    assert http.get("/missing1").status_code == 503


def test_collision(api):
    http, db = api
    conflict = ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
    db.put_item.side_effect = [conflict, {}]
    with patch.object(main, "generate_code", side_effect=["abcdefgh", "ijklmnop"]):
        response = http.post("/api/shorten", json={"url": "https://example.org"})
    assert response.json()["short_code"] == "ijklmnop"
