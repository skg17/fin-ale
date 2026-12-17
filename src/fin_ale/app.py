"""The web app. Recap pages arrive with the UI (roadmap step 5)."""

from fastapi import FastAPI

from . import __version__


def create_app() -> FastAPI:
    # The interactive API pages load scripts from a CDN, and Fin-ale only talks to your server.
    app = FastAPI(title="Fin-ale", version=__version__, docs_url=None, redoc_url=None)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    return app
