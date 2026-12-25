"""User administration against the document store, for operators.

The /auth/users API requires an already-authenticated administrator, so the
FIRST admin account can only be created here (or by an existing admin via
the API afterwards). Respects FIELDPROOF_OUTPUT, so it targets the same
database the API uses — including inside the backend container.

  python scripts/manage_user.py create --name "Ada Admin" \
      --email ada@example.com --role administrator
  python scripts/manage_user.py list
  python scripts/manage_user.py set-password ada@example.com
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fieldproof.auth import permissions as perms  # noqa: E402
from fieldproof.auth import users  # noqa: E402


def _password(args) -> str:
    pw = getattr(args, "password", None)
    if pw:
        return pw
    pw1 = getpass.getpass("Password (min 12 chars): ")
    pw2 = getpass.getpass("Confirm password: ")
    if pw1 != pw2:
        raise SystemExit("passwords do not match")
    return pw1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create", help="create a user account")
    c.add_argument("--name", required=True)
    c.add_argument("--email", required=True)
    c.add_argument("--role", required=True, choices=perms.ROLES)
    c.add_argument("--credentials-status", default="unverified",
                   choices=perms.CREDENTIAL_STATUSES)
    c.add_argument("--password", help="omit to be prompted (not echoed)")

    sub.add_parser("list", help="list user accounts")

    s = sub.add_parser("set-password", help="reset a user's password")
    s.add_argument("email")
    s.add_argument("--password", help="omit to be prompted (not echoed)")

    args = ap.parse_args()

    if args.cmd == "create":
        user = users.create_user(
            full_name=args.name, email=args.email,
            password=_password(args), role=args.role,
            credentials_status=args.credentials_status)
        print(f"created {user['email']} ({user['role']}, id {user['user_id']})")
    elif args.cmd == "list":
        for u in users.list_users():
            print(f"{u['email']:38} {u['role']:20} {u['status']:10} "
                  f"credentials={u.get('credentials_status', '')}")
    elif args.cmd == "set-password":
        user = users.get_user_by_email(args.email)
        if not user:
            raise SystemExit(f"no user with email {args.email!r}")
        users.set_password(user["user_id"], _password(args))
        print(f"password updated for {user['email']}")


if __name__ == "__main__":
    main()
