"""Application configuration, loaded from environment variables.

Uses pydantic-settings so config is validated and typed. In local dev the values come from
the repo-root .env (see .env.example); in Docker they are injected by docker-compose.
"""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The signing key a local stack uses when none is configured. Public, because it is in this
# file, so it is refused anywhere but development (see `_refuse_the_development_secret`).
DEVELOPMENT_JWT_SECRET = "northstar-development-only-signing-key-do-not-deploy"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_name: str = "NorthStar API"
    environment: str = "development"

    # Database. Full SQLAlchemy URL. Defaults match docker-compose for zero-config local dev.
    database_url: str = "postgresql+psycopg://northstar:northstar@localhost:5432/northstar"

    # CORS: which web origins may call the API. The Next.js dev server by default.
    cors_origins: list[str] = ["http://localhost:3000"]

    # Where the sport modules live (packages/shared/sports). Unset means "find them from the
    # repository checkout", which is right for local runs; the API image sets it explicitly.
    sport_modules_dir: str | None = None

    # The local language model behind the profile summary (app/services/summary.py). Ollama
    # runs in docker-compose behind the `llm` profile. With it off, the profile says so and
    # shows no summary. An empty OLLAMA_URL turns the summary off entirely.
    ollama_url: str | None = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    # The assistant only reads questions into a fixed form (app/services/assistant.py), which
    # the 3B model does as well as the 7B and about ten times faster: it fits in a 4 GB GPU.
    # Measured by apps/api/eval/run_assistant_eval.py; numbers in ml/README.md, "Assistant".
    ollama_assistant_model: str = "qwen2.5:3b"
    # Who reads the assistant's questions: "model" (the model above, with fixed rules as the
    # fallback when it is not running) or "rules" (never ask the model). "rules" is for a
    # machine where the model is too slow or will not load, such as a demo laptop with no GPU.
    # How often each reads right: ml/README.md, "Assistant".
    assistant_reader: Literal["model", "rules"] = "model"
    # How many of the summary model's layers Ollama may put on the GPU; unset lets it choose.
    # The GPU compose file sets 0: on a 4 GB card the 7B summary model and the 3B assistant
    # model do not both fit, and Ollama swapping them made the Ask screen fail for about a
    # minute after a profile was opened. With the summary on the CPU, the assistant keeps
    # the GPU and both stay loaded: Ask answers in 2 to 3 seconds throughout, and a summary
    # takes about 80 seconds instead of about 50. Measured in the PR that added this.
    ollama_summary_num_gpu: int | None = None

    # Where coaches' match videos are kept (app/services/video_upload.py). They are real footage,
    # so the folder must be outside the repository. Unset turns uploading off and the screen says so.
    video_dir: str | None = None
    # The largest video a coach may send, and the disk space an upload must leave free.
    video_max_mb: int = 4000
    video_keep_free_mb: int = 5000

    # Sessions: a signed token in an HttpOnly cookie. See app/security.py.
    jwt_secret: str = DEVELOPMENT_JWT_SECRET
    session_hours: int = 8
    # Send the cookie over HTTPS only. Unset means "everywhere except development", because
    # the local stack runs on plain http://localhost.
    cookie_secure: bool | None = None

    @property
    def session_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment != "development"

    @model_validator(mode="after")
    def _refuse_the_development_secret(self) -> "Settings":
        """Outside development, a missing or weak signing key stops the API from starting.

        Anyone holding the key can mint a session for any account, including an admin, and
        the development key is published in this file. Failing at startup is louder than a
        warning nobody reads.
        """
        if self.environment != "development" and (
            self.jwt_secret == DEVELOPMENT_JWT_SECRET or len(self.jwt_secret) < 32
        ):
            raise ValueError(
                "JWT_SECRET must be set to a random value of at least 32 characters outside "
                "development. Generate one with: python -c \"import secrets; "
                "print(secrets.token_urlsafe(48))\""
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance so we parse the environment only once."""
    return Settings()
