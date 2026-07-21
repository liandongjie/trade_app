class BusinessError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int = 409,
        current_status: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.current_status = current_status

