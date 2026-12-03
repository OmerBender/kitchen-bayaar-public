"""Client-facing errors: a stable machine-readable code plus a Hebrew message.

Every error the API returns has the shape {"code": "...", "message": "..."} (optionally
"details"). Codes are for the frontend, messages are for people; the frontend may still map
codes to its own Hebrew strings.
"""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, headers: dict | None = None):
        super().__init__(status_code=status_code, detail={"code": code, "message": message}, headers=headers)
        self.code = code
        self.message = message


# --- common errors ------------------------------------------------------------


def unauthenticated() -> ApiError:
    return ApiError(status.HTTP_401_UNAUTHORIZED, "unauthenticated", "נדרשת התחברות למערכת")


def invalid_credentials() -> ApiError:
    # Deliberately identical for wrong password, unknown user, inactive user and wrong portal.
    return ApiError(status.HTTP_401_UNAUTHORIZED, "invalid_credentials", "שם המשתמש או הסיסמה שגויים")


def session_expired() -> ApiError:
    return ApiError(status.HTTP_401_UNAUTHORIZED, "session_expired", "פג תוקף ההתחברות, יש להתחבר מחדש")


def forbidden() -> ApiError:
    return ApiError(status.HTTP_403_FORBIDDEN, "forbidden", "אין לך הרשאה לבצע פעולה זו")


def csrf_invalid() -> ApiError:
    return ApiError(status.HTTP_403_FORBIDDEN, "csrf_invalid", "הבקשה נדחתה מטעמי אבטחה, יש לרענן את הדף ולנסות שוב")


def too_many_attempts(retry_after_seconds: int) -> ApiError:
    minutes = max(1, -(-retry_after_seconds // 60))  # ceil
    wait = "כדקה" if minutes == 1 else f"כ-{minutes} דקות"
    return ApiError(
        status.HTTP_429_TOO_MANY_REQUESTS,
        "too_many_attempts",
        f"בוצעו יותר מדי ניסיונות התחברות, יש להמתין {wait} ולנסות שוב",
        headers={"Retry-After": str(retry_after_seconds)},
    )


def reauth_failed() -> ApiError:
    """The signed-in person's own password did not match (sensitive action)."""
    return ApiError(status.HTTP_403_FORBIDDEN, "reauth_failed", "הסיסמה הנוכחית שלך שגויה")


def password_rejected(message: str) -> ApiError:
    """New password breaks the policy or is already in use. `message` is Hebrew, never the password."""
    return ApiError(422, "password_rejected", message)


def not_found(what: str = "המשאב המבוקש", code: str = "not_found") -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, code, f"{what} לא נמצא")


def conflict(code: str, message: str) -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, code, message)


def unprocessable(code: str, message: str) -> ApiError:
    """Business-rule violation in otherwise well-formed input."""
    return ApiError(422, code, message)


# --- handlers -----------------------------------------------------------------


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            body = exc.detail
        else:
            body = {"code": _default_code(exc.status_code), "message": _default_message(exc.status_code)}
        return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"field": ".".join(str(p) for p in err.get("loc", ()) if p != "body"), "type": err.get("type", "")}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"code": "validation_error", "message": "הנתונים שנשלחו אינם תקינים", "details": details},
        )


def _default_code(status_code: int) -> str:
    return {401: "unauthenticated", 403: "forbidden", 404: "not_found", 405: "method_not_allowed"}.get(
        status_code, "error"
    )


def _default_message(status_code: int) -> str:
    return {
        401: "נדרשת התחברות למערכת",
        403: "אין לך הרשאה לבצע פעולה זו",
        404: "המשאב המבוקש לא נמצא",
        405: "הפעולה אינה נתמכת",
    }.get(status_code, "אירעה שגיאה")
