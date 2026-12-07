"""Configuration loader for providers, models, and role assignments."""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class ConfigurationError(Exception):
    """Raised when configuration files or required API credentials are invalid."""


class ProviderConfig(BaseModel):
    """Configuration for a single LLM inference provider."""

    model_config = ConfigDict(extra="forbid")

    type: str
    base_url: str
    api_key_env: str | None = None
    timeout_seconds: float = Field(default=60.0, gt=0)
    verified_at: str
    docs_url: str


class ModelConfig(BaseModel):
    """Configuration for a single selectable model entry."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model_id: str
    model_family: str
    supports_json_mode: bool = True
    supports_strict_schema: bool = False
    max_output_tokens: int = Field(default=2048, gt=0)
    rpm_limit: int = Field(default=30, gt=0)
    tpm_limit: int = Field(default=10000, gt=0)
    otpm_limit: int | None = Field(default=None, gt=0)
    max_concurrency: int = Field(default=4, gt=0)
    input_cost_per_1m_usd: float | None = Field(default=None, ge=0.0)
    output_cost_per_1m_usd: float | None = Field(default=None, ge=0.0)
    pricing_tier: str = "unknown"
    pricing_source: str | None = None
    allowed_model_versions: list[str] = Field(default_factory=list)
    strict_model_version: bool = False
    verified_at: str
    docs_url: str


class AppConfig(BaseModel):
    """Combined validated application configuration."""

    model_config = ConfigDict(extra="forbid")

    providers: dict[str, ProviderConfig]
    models: dict[str, ModelConfig]
    roles: dict[str, str]

    def get_model(self, model_key: str) -> tuple[ModelConfig, ProviderConfig]:
        """Return (ModelConfig, ProviderConfig) for a configured model key."""
        if model_key not in self.models:
            raise ConfigurationError(f"Unknown model key: '{model_key}'")
        model_cfg = self.models[model_key]
        if model_cfg.provider not in self.providers:
            raise ConfigurationError(
                f"Model '{model_key}' references unknown provider '{model_cfg.provider}'"
            )
        return model_cfg, self.providers[model_cfg.provider]

    def get_role_model(self, role: str) -> tuple[ModelConfig, ProviderConfig]:
        """Return (ModelConfig, ProviderConfig) for a configured role."""
        if role not in self.roles:
            raise ConfigurationError(f"Unknown role: '{role}'")
        return self.get_model(self.roles[role])


def load_dotenv(dotenv_path: Path = Path(".env")) -> None:
    """Load key=value pairs from a .env file into os.environ without overwriting."""
    if not dotenv_path.is_file():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def resolve_api_key(provider_cfg: ProviderConfig) -> str | None:
    """Resolve provider API key from environment; raise if required and missing."""
    if not provider_cfg.api_key_env:
        return None
    value = os.environ.get(provider_cfg.api_key_env, "").strip()
    if not value:
        raise ConfigurationError(
            f"Missing required API key environment variable: {provider_cfg.api_key_env}"
        )
    return value


def load_app_config(providers_path: Path, models_path: Path) -> AppConfig:
    """Load and cross-validate providers.yaml and models.yaml."""
    if not providers_path.exists():
        raise ConfigurationError(f"Providers config not found: {providers_path}")
    if not models_path.exists():
        raise ConfigurationError(f"Models config not found: {models_path}")

    raw_providers = yaml.safe_load(providers_path.read_text(encoding="utf-8")) or {}
    raw_models = yaml.safe_load(models_path.read_text(encoding="utf-8")) or {}

    providers = {
        k: ProviderConfig.model_validate(v) for k, v in raw_providers.get("providers", {}).items()
    }
    models = {k: ModelConfig.model_validate(v) for k, v in raw_models.get("models", {}).items()}
    roles: dict[str, str] = raw_models.get("roles", {})

    cfg = AppConfig(providers=providers, models=models, roles=roles)
    for model_key in cfg.models:
        cfg.get_model(model_key)
    for role in cfg.roles:
        cfg.get_role_model(role)

    return cfg
