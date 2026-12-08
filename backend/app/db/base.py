"""Declarative base for ORM models (none exist yet)."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class all ORM models will inherit from."""
