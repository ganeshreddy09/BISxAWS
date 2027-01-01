"""Internal, single-use permits issued after accounting and admission.

This prevents accidental calls around the guard. Python code running in the
same process remains trusted and can access private implementation details.
"""

from threading import Lock

from app.core.errors import APIError

_ISSUER = object()


class _InvocationPermit:
    def __init__(self, issuer, settings, operation, args, max_output):
        self._issuer = issuer
        self._settings = settings
        self._operation = operation
        self._args = args
        self._max_output = max_output
        self._used = False
        self._lock = Lock()

    def consume(self, settings, operation, args, max_output):
        with self._lock:
            if (self._issuer is not _ISSUER or self._used or self._settings is not settings
                    or self._operation != operation or self._args != args or self._max_output != max_output):
                raise APIError(503, "AI_INVOCATION_REQUIRED", "A protected AI invocation is required.")
            self._used = True


def _issue_permit(settings, operation, args, max_output):
    return _InvocationPermit(_ISSUER, settings, operation, args, max_output)


def consume_permit(permit, settings, operation, args, max_output):
    if type(permit) is not _InvocationPermit:
        raise APIError(503, "AI_INVOCATION_REQUIRED", "A protected AI invocation is required.")
    permit.consume(settings, operation, args, max_output)
