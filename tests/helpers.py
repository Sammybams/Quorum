"""Small helpers shared by the tests."""


def pw(label: str) -> str:
    """A throwaway password for a test account, built from a readable label."""
    return f"{label}-pass-1"
