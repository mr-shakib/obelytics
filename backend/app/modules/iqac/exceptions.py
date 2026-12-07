class IqacError(Exception):
    """An IQAC request that can't be carried out; ``status_code`` is the HTTP status."""

    status_code = 409


class NotFoundError(IqacError):
    status_code = 404


class ForbiddenError(IqacError):
    status_code = 403


class InvalidError(IqacError):
    status_code = 422


class ConflictError(IqacError):
    status_code = 409


class StorageFailedError(IqacError):
    status_code = 502
