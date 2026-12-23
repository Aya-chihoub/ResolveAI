import json

import httpx
import pytest

from resolveai import provider


@pytest.mark.parametrize(
    "citation,action,bad",
    [
        ("logs", "open_port", False),
        ("ghost", "open_port", True),
        ("logs", "cmd.exe", True),
    ],
)
def test_model_contract(monkeypatch, citation, action, bad):
    for name, value in dict(
        RESOLVE_API_KEY="test", RESOLVE_MODEL="fake", INPUT_USD_M="1", OUTPUT_USD_M="2"
    ).items():
        monkeypatch.setenv(name, value)

    def post(self, url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer test"
        content = json.dumps(
            dict(cause="database", action=action, citations=[citation])
        )
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50},
            },
        )

    monkeypatch.setattr(httpx.Client, "post", post)
    vote = provider.advise({"logs": "ECONNREFUSED"})
    assert vote["unsupported"] == bad
    assert vote["cost"] == pytest.approx(0.0002)
    assert vote["action"] != "cmd.exe"
