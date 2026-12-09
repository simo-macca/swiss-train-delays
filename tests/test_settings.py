from swiss_train_delays.settings import Settings

# Tests run in their own temporary folder (tests/conftest.py), so `.env` here is a test file.


def test_key_comes_from_the_env_file_and_stays_hidden(monkeypatch, tmp_path):
    monkeypatch.delenv("OTD_CKAN_KEY", raising=False)
    (tmp_path / ".env").write_text('# comment\nOTD_CKAN_KEY="abc123"\nOTHER=x\n')
    key = Settings().otd_ckan_key
    assert key is not None
    assert key.get_secret_value() == "abc123"
    assert "abc123" not in repr(Settings())
    assert "abc123" not in str(key)


def test_shell_variable_wins_over_the_env_file(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("OTD_CKAN_KEY=from-file\n")
    monkeypatch.setenv("OTD_CKAN_KEY", "from-shell")
    key = Settings().otd_ckan_key
    assert key is not None
    assert key.get_secret_value() == "from-shell"
    monkeypatch.setenv("OTD_CKAN_KEY", "")  # an empty shell variable turns the key off
    assert Settings().otd_ckan_key is None


def test_no_key_without_env_file_or_with_an_empty_value(monkeypatch, tmp_path):
    monkeypatch.delenv("OTD_CKAN_KEY", raising=False)
    assert Settings().otd_ckan_key is None  # no .env
    (tmp_path / ".env").write_text("OTD_CKAN_KEY=\n")  # the .env.example line, not filled in
    assert Settings().otd_ckan_key is None
