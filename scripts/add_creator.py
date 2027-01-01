"""Add the first creator to the Quorum team. After that, use the team page in Quorum.

    python scripts/add_creator.py someone@example.com         shows what would change
    python scripts/add_creator.py someone@example.com --yes   does it

Works on whichever database MONGODB_CONNECTION_STRING points to. The person needs a Quorum account already.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import team, two_step  # noqa: E402
from app.database import store  # noqa: E402


def main(email: str, really: bool) -> int:
    person = store.find_one("users", {"email": email.strip().lower()})
    if not person:
        print("No Quorum account uses that email.")
        return 1
    print(f"Account found. Email confirmed: {bool(person.get('email_verified'))}. Two-step sign-in on: {two_step.find(store, person.id) is not None}.")
    print(f"Creators now: {store.count('quorum_team', {'role': team.CREATOR})}.")
    if not really:
        print("Nothing changed. Add --yes to make them a creator.")
        return 0
    team.put(store, person, team.CREATOR, None)
    print("Done. They're a creator.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or "@" not in sys.argv[1]:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], "--yes" in sys.argv[2:]))
