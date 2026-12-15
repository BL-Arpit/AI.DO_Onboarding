"""Bounded integer parsing with caller-owned legacy error contracts."""

import os


def bounded_int_env(name, default, minimum, maximum, *, invalid_error=None, range_error=None):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        if invalid_error is not None:
            raise invalid_error() from None
        raise
    if not minimum <= value <= maximum:
        if range_error is not None:
            raise range_error()
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value
