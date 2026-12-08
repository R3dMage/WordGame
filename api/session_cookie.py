"""Apply the browser session cookie consistently across game handlers."""

from flask import Response


def set_new_session_cookie(
    response: Response, session_token: str | None, max_age: int, secure_cookies: bool,
) -> None:
    if session_token is not None:
        response.set_cookie(
            "wordgame_session", session_token,
            max_age=max_age,
            secure=secure_cookies,
            httponly=True,
            samesite="Lax",
            path="/",
        )
