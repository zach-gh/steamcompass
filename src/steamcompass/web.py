"""Minimal process health only; no persistence, providers or private routes."""

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from steamcompass.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    # Validate direct callers too; settings deliberately do not enable providers.
    settings = settings or Settings()
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
