"""Failures with a message that is safe to show. None may contain the API key."""


class FinAleError(Exception):
    """Base for every expected failure."""


class InvalidSettings(FinAleError):
    pass


class ServerUnreachable(FinAleError):
    pass


class BrowserBlocked(ServerUnreachable):
    """The browser gave no answer and no reason: a wrong address, CORS, mixed content and a
    refused local network permission all look the same to a page."""


class ServerTimeout(ServerUnreachable):
    pass


class CertificateProblem(FinAleError):
    pass


class Redirected(FinAleError):
    pass


class NotJellyfin(FinAleError):
    pass


class UnsupportedVersion(FinAleError):
    pass


class InvalidApiKey(FinAleError):
    pass


class NotAdmin(FinAleError):
    pass


class ServerFailure(FinAleError):
    """Jellyfin, or a proxy in front of it, answered with an error status."""


class InvalidResponse(FinAleError):
    """The answer did not have the documented shape."""


class TooMuchData(FinAleError):
    pass


class EmptyHistory(FinAleError):
    pass
