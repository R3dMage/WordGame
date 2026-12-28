"""Translate application errors into public JSON responses."""

from flask import Response, current_app, jsonify

from application.game_storage import StorageError, StorageUnavailable


def error_response(error_code: str, message: str, status_code: int) -> Response:
    response = jsonify(errorCode=error_code, message=message)
    response.status_code = status_code
    return response


def storage_error_response(error: StorageError, log_message: str) -> Response:
    if isinstance(error, StorageUnavailable):
        response = error_response("ST-001", "Storage is temporarily busy. Please retry shortly.", 503)
        response.headers["Retry-After"] = "1"
        return response

    current_app.logger.exception(log_message)
    return error_response("ST-002", "Unable to complete the operation.", 500)
