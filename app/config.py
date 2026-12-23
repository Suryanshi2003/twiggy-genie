from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_file_encoding="utf-8")

    # --- core ---
    env: str = "development"
    database_url: str = ""
    auto_seed: bool = True
    data_dir: str = "data/twiggy_genie_v1"

    # --- commerce rules ---
    travel_speed_kmh: float = 20
    high_value_limit: int = 2000
    spicy_min_level: int = 4
    confirmation_ttl_minutes: int = 10
    simulator_stage_seconds: float = 45.0
    simulator_tick_seconds: float = 1.0

    # --- agent / LLM ---
    llm_api_key: str = ""
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_model: str = "gemini-3.5-flash-lite"
    llm_price_input_per_m: float = 0.30
    llm_price_output_per_m: float = 2.50
    llm_max_tool_rounds: int = 12
    llm_timeout_seconds: float = 45.0

    # --- web ---
    frontend_dist: str = "web/dist"
    cors_origins: str = "*"


settings = Settings()
