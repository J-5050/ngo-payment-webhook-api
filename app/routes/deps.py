import hmac
from collections.abc import Generator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database import get_db

bearer_scheme = HTTPBearer(auto_error=False)


def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> str:
    if not settings.api_auth_token:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Admin authentication is not configured")
    if credentials is None or credentials.scheme.lower() != "bearer" or not hmac.compare_digest(
        credentials.credentials.encode("utf-8"), settings.api_auth_token.encode("utf-8")
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Valid bearer token required", headers={"WWW-Authenticate": "Bearer"})
    return "admin"


def db_session(db: Session = Depends(get_db)) -> Generator[Session, None, None]:
    yield db