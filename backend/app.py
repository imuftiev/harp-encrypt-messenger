from fastapi import FastAPI
from sqlalchemy import text

from api.routers.admin import router as admin_router
from api.routers.auth import router as auth_router
from api.routers.document import router as document_router
from api.routers.message import router as message_router
from api.routers.user import router as user_router
from core.dependencies.dependencies import Database
from core.exception.exception_handler import register_exception_handler
from core.middleware.middleware import register_middleware


def create_app() -> FastAPI:
    app = FastAPI(title="Harp Messenger")
    register_exception_handler(app)
    register_middleware(app)
    for router in (auth_router, user_router, message_router, admin_router, document_router):
        app.include_router(router)

    @app.get("/health", include_in_schema=False)
    async def health(session: Database) -> dict[str, str]:
        await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
