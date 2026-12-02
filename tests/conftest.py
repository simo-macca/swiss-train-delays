import httpx
import pytest

from swiss_train_delays import download


@pytest.fixture(autouse=True)
def run_in_tmp_dir(tmp_path, monkeypatch):
    """Run every test inside its own temporary folder.

    Default paths such as data/raw, data/staged and data/processed are relative, so a test that
    forgets to pass a folder writes into tmp_path instead of the real data/ of the repository.
    Fixtures are read through absolute paths (Path(__file__).parent / "fixtures").
    """
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail any test that would reach a real server: the shared client gets a transport that
    raises. Tests that need HTTP replace it with their own fake server (tests/test_download.py).
    RuntimeError is not a network error, so the pipeline doesn't swallow it as "not available".
    """

    def refuse(request: httpx.Request) -> httpx.Response:
        raise RuntimeError(f"tests must not use the network: {request.method} {request.url}")

    monkeypatch.setattr(download, "_client", download.new_client(httpx.MockTransport(refuse)))
