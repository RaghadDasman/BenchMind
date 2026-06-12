from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import event, text
from app.config import get_settings
from typing import AsyncGenerator
import structlog

log = structlog.get_logger()
settings = get_settings()


class Base(DeclarativeBase):
    pass


# ── Engine ─────────────────────────────────────────────────────────────────
engine_kwargs = {
    "echo": settings.database_echo,
    "pool_pre_ping": True,
}

if not settings.database_url.startswith("sqlite"):
    engine_kwargs["pool_size"] = settings.database_pool_size
    engine_kwargs["max_overflow"] = settings.database_max_overflow

engine = create_async_engine(
    settings.database_url,
    **engine_kwargs
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


# ── Session dependency with RLS ────────────────────────────────────────────
async def get_db(workspace_id: str | None = None) -> AsyncGenerator[AsyncSession, None]:
    """
    Yields an async session with PostgreSQL RLS context set.
    When workspace_id is provided, all tenant-scoped tables are
    automatically filtered by that workspace.
    """
    async with AsyncSessionLocal() as session:
        if workspace_id:
            await session.execute(
                text("SELECT set_config('app.workspace_id', :wid, TRUE)"),
                {"wid": str(workspace_id)},
            )
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def create_all_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
