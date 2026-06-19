class ClientInitializeError(RuntimeError):
    """Raised when bringing up the Steam client connection fails.

    `failure` names which step failed, mirroring SAM.API.ClientInitializeFailure,
    so callers can show specific guidance (e.g. "Steam is not running").
    """

    def __init__(self, failure: str, message: str = ""):
        super().__init__(message or failure)
        self.failure = failure
