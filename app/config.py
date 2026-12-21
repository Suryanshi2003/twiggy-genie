from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --database--
    database_url:str =""

    travel_speed_kmh:int = 20
    high_value_limit:int =2000
    spicy_min_level:int =4
    confirmation_ttl_minutes:int = 10

settings=Settings()
