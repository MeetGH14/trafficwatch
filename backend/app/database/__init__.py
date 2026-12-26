from sqlalchemy.orm import sessionmaker

from app.database.connection import engine
from app.database.models import Base

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
