class AppError(Exception):
    code = "internal_error"
    message = "Internal server error"

    def __init__(self, message: str | None = None):
        self.message = message or self.message
        super().__init__(self.message)


class NotFoundError(AppError):
    code = "NOT_FOUND"
    message = "Resource not found"


class AuthenticationError(AppError):
    code = "AUTHENTICATION_ERROR"
    message = "Authentication required"


class InvalidCredentialsError(AuthenticationError):
    code = "INVALID"
    message = "Invalid login or password"


class ConflictError(AppError):
    code = "CONFLICT"
    message = "Resource already exists"


class ForbiddenError(AppError):
    code = "FORBIDDEN"
    message = "Access denied"


class InvalidMessageError(AppError):
    code = "invalid_encrypted_message"
    message = "Invalid encrypted message"


class KeyUnavailableError(AppError):
    code = "message_key_unavailable"
    message = "Message key is unavailable"


class DocumentUnavailableError(AppError):
    code = "document_unavailable"
    message = "A signed PDF is currently unavailable"
