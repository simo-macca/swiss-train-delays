import pytest


@pytest.fixture(autouse=True)
def run_in_tmp_dir(tmp_path, monkeypatch):
    """Run every test inside its own temporary folder.

    Default paths such as data/raw, data/staged and data/processed are relative, so a test that
    forgets to pass a folder writes into tmp_path instead of the real data/ of the repository.
    Fixtures are read through absolute paths (Path(__file__).parent / "fixtures").
    """
    monkeypatch.chdir(tmp_path)
