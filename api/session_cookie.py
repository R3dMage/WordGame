"""Apply the browser session cookie consistently across game handlers."""

from flask import Response


def set_cookie_on_response(
    response: Response, session_token: str | None, max_age: int, secure_cookies: bool,
) -> None:
    """Set the response's session cookie when a token is supplied; otherwise leave it unchanged."""
    if session_token is not None:
        response.set_cookie(
            "wordgame_session", session_token,
            max_age=max_age,
            secure=secure_cookies,
            httponly=True,
            samesite="Lax",
            path="/",
        )
