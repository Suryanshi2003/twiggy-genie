class ServiceError(Exception):
    """A business-rule failure with a machine-readable code.

    `code` is stable and safe for clients/evals to branch on; `message` is a
    human/LLM-readable explanation. `status_code` is the HTTP mapping.
    """

    status_code = 400

    def __init__(self, code: str, message: str, *, status_code: int | None = None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        if status_code is not None:
            self.status_code = status_code

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message}
