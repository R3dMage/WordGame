"""Write a session cookie directly on the response being returned."""

from flask import Response

from application.identity_models import NewSessionCookie


SESSION_COOKIE_NAME = "wordgame_session"


def set_cookie_on_response(response: Response, cookie: NewSessionCookie, secure_cookies: bool) -> None:
    response.set_cookie(
        SESSION_COOKIE_NAME,
        cookie.token,
        max_age=cookie.max_age_seconds,
        secure=secure_cookies,
        httponly=True,
        samesite="Lax",
        path="/",
    )
