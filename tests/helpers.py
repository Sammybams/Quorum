"""Small helpers shared by the tests."""

from app import two_step


def pw(label: str) -> str:
    """A throwaway password for a test account, built from a readable label."""
    return f"{label}-pass-1"


class Clock:
    """Stands in for the time that two-step sign-in codes depend on, so tests don't wait for new ones."""

    now = 1_800_000_000

    def time(self):
        return self.now


clock = Clock()


class Phone:
    """An authenticator app set up for one account."""

    def __init__(self, client, headers, password):
        r = client.post("/api/v1/auth/two-step/setup", headers=headers, json={"password": password})
        assert r.status_code == 200, r.text
        self.secret = r.json()["secret"]
        r = client.post("/api/v1/auth/two-step/turn-on", headers=headers, json={"code": self.code()})
        assert r.status_code == 200, r.text
        self.recovery = r.json()["recovery_codes"]
        self.headers = {"Authorization": "Bearer " + r.json()["access_token"]}
        self.refresh_token = r.json()["refresh_token"]

    def code(self):
        """What the app shows now."""
        return two_step.code_at(self.secret, clock.now // 30)

    def next_code(self):
        clock.now += 30
        return self.code()

    def wrong(self):
        """A six-digit code that isn't any of the ones currently accepted."""
        near = {two_step.code_at(self.secret, clock.now // 30 + i) for i in range(-3, 4)}
        return next(c for c in ("000000", "111111", "222222", "333333", "444444", "555555", "666666", "777777") if c not in near)
