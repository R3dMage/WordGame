"""JSON formatting for public API error codes and safe caller-facing messages."""

from flask import Response, jsonify


def error_response(error_code: str, message: str, status_code: int) -> Response:
    response = jsonify(errorCode=error_code, message=message)
    response.status_code = status_code
    return response
