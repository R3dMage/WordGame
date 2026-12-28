"""Store players and games in SQLite. Each write method owns its transaction."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3

from application.game_models import GameCreation, GameJoin, GameLookupResult
from application.game_storage import (
    AlreadyInGame, GameStorage, InviteUnavailable, StorageError, StorageUnavailable,
)
from application.identity_models import Player, PlayerSession
from application.identity_storage import IdentityStorage


class UnsupportedSchemaError(RuntimeError):
    """Startup cannot safely use this database version; existing data is retained."""


class SqliteGameStorage(GameStorage, IdentityStorage):
    SCHEMA_VERSION = 3

    def __init__(self, database_path: str | Path, timeout_seconds: float = 5):
        self.database_path = Path(database_path)
        self.timeout_seconds = timeout_seconds

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as database:
            database.execute("BEGIN IMMEDIATE")
            # SQLite starts a new file at version zero. We set the version once, after creating its tables.
            version = database.execute("PRAGMA user_version").fetchone()[0]
            if version == self.SCHEMA_VERSION:
                return
            if version != 0:
                raise UnsupportedSchemaError(
                    f"Database {self.database_path} has version {version}. "
                    f"Expected version {self.SCHEMA_VERSION}. No changes were made."
                )

            self._create_tables(database)
            database.execute(f"PRAGMA user_version = {self.SCHEMA_VERSION}")

    def _create_tables(self, database: sqlite3.Connection) -> None:
        database.execute("""
            CREATE TABLE players (
                id TEXT NOT NULL PRIMARY KEY,
                display_name TEXT
            )
        """)
        database.execute("""
            CREATE TABLE sessions (
                token_hash TEXT NOT NULL PRIMARY KEY,
                player_id TEXT NOT NULL REFERENCES players(id),
                expires_at INTEGER NOT NULL
            )
        """)
        database.execute("""
            CREATE TABLE games (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK (status IN ('waiting', 'ready'))
            )
        """)
        database.execute("""
            CREATE TABLE game_seats (
                game_id TEXT NOT NULL REFERENCES games(id),
                seat INTEGER NOT NULL CHECK (seat IN (1, 2)),
                player_id TEXT NOT NULL REFERENCES players(id),
                PRIMARY KEY (game_id, seat),
                UNIQUE (game_id, player_id)
            )
        """)
        database.execute("""
            CREATE TABLE game_invites (
                invite_hash TEXT NOT NULL PRIMARY KEY,
                game_id TEXT NOT NULL UNIQUE REFERENCES games(id)
            )
        """)

    def save_player_and_session(self, player: Player, session: PlayerSession) -> None:
        if session.player_id != player.id:
            raise ValueError("The session must belong to the new player.")
        with self._connection() as database:
            database.execute("BEGIN IMMEDIATE")
            database.execute(
                "INSERT INTO players (id, display_name) VALUES (?, ?)",
                (player.id, player.display_name),
            )
            database.execute(
                "INSERT INTO sessions (player_id, token_hash, expires_at) VALUES (?, ?, ?)",
                (session.player_id, session.token_hash, session.expires_at),
            )

    def find_session(self, token_hash: str) -> PlayerSession | None:
        with self._connection() as database:
            session_row = database.execute(
                "SELECT player_id, token_hash, expires_at FROM sessions WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
        if session_row is None:
            return None
        return PlayerSession(
            player_id=session_row["player_id"],
            token_hash=session_row["token_hash"],
            expires_at=session_row["expires_at"],
        )

    def find_game_for_player(self, game_id: str, player_id: str) -> GameLookupResult | None:
        with self._connection() as database:
            game_row = database.execute(
                """
                SELECT games.id, games.status, game_seats.seat
                FROM games
                LEFT JOIN game_seats
                    ON game_seats.game_id = games.id AND game_seats.player_id = ?
                WHERE games.id = ?
                """,
                (player_id, game_id),
            ).fetchone()
        if game_row is None:
            return None
        return GameLookupResult(game_row["id"], game_row["status"], game_row["seat"])

    def save_creation(self, creation: GameCreation) -> None:
        with self._connection() as database:
            database.execute("BEGIN IMMEDIATE")
            database.execute(
                "INSERT INTO games (id, status) VALUES (?, ?)",
                (creation.game_id, creation.status),
            )
            database.execute(
                "INSERT INTO game_seats (game_id, seat, player_id) VALUES (?, ?, ?)",
                (creation.game_id, creation.seat, creation.player_id),
            )
            database.execute(
                "INSERT INTO game_invites (invite_hash, game_id) VALUES (?, ?)",
                (creation.invite_hash, creation.game_id),
            )

    def redeem_invite(self, game_join: GameJoin) -> str:
        with self._connection() as database:
            database.execute("BEGIN IMMEDIATE")
            invite_row = database.execute(
                """
                SELECT game_invites.game_id FROM game_invites
                JOIN games ON games.id = game_invites.game_id
                WHERE invite_hash = ? AND games.status = 'waiting'
                  AND NOT EXISTS (
                      SELECT 1 FROM game_seats
                      WHERE game_seats.game_id = games.id AND seat = 2
                  )
                """,
                (game_join.invite_hash,),
            ).fetchone()
            if invite_row is None:
                raise InviteUnavailable()
            game_id = invite_row["game_id"]
            membership = database.execute(
                "SELECT 1 FROM game_seats WHERE game_id = ? AND player_id = ?",
                (game_id, game_join.player_id),
            ).fetchone()
            if membership is not None:
                raise AlreadyInGame()
            database.execute(
                "INSERT INTO game_seats (game_id, seat, player_id) VALUES (?, 2, ?)",
                (game_id, game_join.player_id),
            )
            database.execute("UPDATE games SET status = 'ready' WHERE id = ?", (game_id,))
            database.execute("DELETE FROM game_invites WHERE invite_hash = ?", (game_join.invite_hash,))
        return game_id

    @contextmanager
    def _connection(self):
        try:
            # closing releases the connection; the inner context commits or rolls back.
            with closing(sqlite3.connect(
                self.database_path,
                timeout=self.timeout_seconds,
                autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL,
            )) as database:
                database.row_factory = sqlite3.Row
                database.execute("PRAGMA foreign_keys = ON")
                with database:
                    yield database
        except sqlite3.Error as error:
            if error.sqlite_errorname.startswith(("SQLITE_BUSY", "SQLITE_LOCKED")):
                raise StorageUnavailable("Game storage is busy") from error
            raise StorageError("Game storage operation failed") from error
