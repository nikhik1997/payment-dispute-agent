import os
from dataclasses import dataclass

ROLES = ("analyst", "reviewer", "senior_reviewer")


@dataclass(frozen=True)
class Principal:
    name: str
    role: str


@dataclass(frozen=True)
class Settings:
    bank_url: str
    database_path: str
    api_keys: dict[str, Principal]
    agent_model: str
    claude_model: str

    @staticmethod
    def from_env() -> "Settings":
        return Settings(
            bank_url=os.environ.get("BANK_URL", "http://127.0.0.1:8001"),
            database_path=os.environ.get("DATABASE_PATH", "disputes.db"),
            api_keys=parse_api_keys(os.environ.get("API_KEYS", "")),
            agent_model=os.environ.get("AGENT_MODEL", "offline"),
            claude_model=os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5"),
        )


def parse_api_keys(raw: str) -> dict[str, Principal]:
    """Fail at startup, loudly, rather than run with no authentication."""
    keys: dict[str, Principal] = {}
    for item in filter(None, (part.strip() for part in raw.split(","))):
        pieces = item.split(":")
        if len(pieces) != 3 or not all(pieces) or pieces[1] not in ROLES:
            raise ValueError(f"API_KEYS entries must be key:role:name, with role one of {ROLES}")
        keys[pieces[0]] = Principal(name=pieces[2], role=pieces[1])
    if not keys:
        raise ValueError("API_KEYS is empty. Copy .env.example to .env to get started.")
    return keys
