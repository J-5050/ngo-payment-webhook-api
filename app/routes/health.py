
from fastapi import APIRouter
from sqlalchemy import text

from app.database import engine

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Check API and database health")
def health() -> dict:
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT 1")).scalar()

        return {
            "status": "ok",
            "database": "ok",
            "result": result
        }

    except Exception as e:
        print("DATABASE ERROR:", repr(e))
        return {
            "status": "degraded",
            "database": "unavailable",
            "error": str(e)
        }
