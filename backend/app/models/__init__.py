"""Import every model module so Base.metadata (used by Alembic) sees all tables."""

from app.models import assessment, identity, learning, platform, progress  # noqa: F401
from app.models.base import Base

__all__ = ["Base"]
