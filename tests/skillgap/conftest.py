import pytest


@pytest.fixture(autouse=True)
def _no_hosted_reader(monkeypatch):
    """Tests stay offline even when the developer has a key in .env.local."""
    from src.skillgap import profile_llm
    monkeypatch.setattr(profile_llm, "api_key", lambda: None)
