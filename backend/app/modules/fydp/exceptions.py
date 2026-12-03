class FYDPError(Exception):
    status_code = 400

    def __init__(self, detail: str | list[str]) -> None:
        super().__init__(detail if isinstance(detail, str) else "; ".join(detail))
        self.detail = detail


class FYDPNotFoundError(FYDPError):
    status_code = 404


class FYDPForbiddenError(FYDPError):
    status_code = 403


class FYDPConflictError(FYDPError):
    status_code = 409


class FYDPInvalidError(FYDPError):
    status_code = 422
