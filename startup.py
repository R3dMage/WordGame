"""Select production dependencies; HTTP and application modules never choose SQLite."""

from collections.abc import Mapping
import os

from flask import Flask

from app import create_app as create_http_app
from application.create_game import CreateGameService
from application.get_game import GetGameService
from application.join_game import JoinGameService
from application.session_lookup import SessionLookup
from infrastructure.sqlite_game_storage import SqliteGameStorage
from infrastructure.system_dependencies import SystemClock, SystemIdentifierGenerator


def create_app(environment: Mapping[str, str] = os.environ) -> Flask:
    # Read the supplied configuration mapping without modifying it. The default
    # is the live process environment; tests supply their own small dictionaries.
    secure_setting = environment.get("WORDGAME_COOKIE_SECURE", "true").lower()
    if secure_setting not in ("true", "false"):
        raise ValueError("WORDGAME_COOKIE_SECURE must be 'true' or 'false'")
    database_path = environment.get("WORDGAME_DATABASE", "instance/wordgame.sqlite3")
    game_storage = SqliteGameStorage(database_path)
    game_storage.initialize()
    session_lookup = SessionLookup(game_storage)
    create_game_service = CreateGameService(
        game_storage, SystemClock(), SystemIdentifierGenerator(), session_lookup
    )
    join_game_service = JoinGameService(
        game_storage, SystemClock(), SystemIdentifierGenerator(), session_lookup
    )
    get_game_service = GetGameService(game_storage, session_lookup, SystemClock())
    return create_http_app(
        create_game_service,
        join_game_service,
        get_game_service,
        secure_cookies=secure_setting == "true",
        public_origin=environment.get("WORDGAME_PUBLIC_ORIGIN"),
    )
