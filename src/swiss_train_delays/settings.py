"""Settings from environment variables and a local, git-ignored .env file (pydantic-settings).

Each field is read from the variable of the same name in upper case (`otd_ckan_key` from
`OTD_CKAN_KEY`). A variable already set in the shell wins over `.env`, also when it is empty
(`OTD_CKAN_KEY= uv run ...` runs without the key); `.env` is read from the folder the command
runs in (template: `.env.example`). An empty key counts as no key.
"""

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # other variables in .env are not an error
    )

    # API key from https://api-manager.opentransportdata.swiss/ (plan "CKAN"). SecretStr prints
    # as '**********' in logs and tracebacks; get_secret_value() gives the key itself.
    otd_ckan_key: SecretStr | None = None

    @field_validator("otd_ckan_key")
    @classmethod
    def _empty_means_no_key(cls, key: SecretStr | None) -> SecretStr | None:
        """`OTD_CKAN_KEY=` (the .env.example line, or an empty shell variable) means no key."""
        return key if key and key.get_secret_value() else None
