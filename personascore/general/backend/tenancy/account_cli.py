# pyright: strict
"""Manage local passwords in an installed API container."""

import argparse
import asyncio
import getpass

from personascore.general.backend.config import get_settings
from personascore.general.backend.store import Store, close_clients
from personascore.general.backend.tenancy.installation_auth import set_password


async def change_password(email: str, password: str, *, reset: bool) -> None:
    """Write a password in the configured installation and close its database connections."""
    if get_settings().selected_auth_mode != "password":
        raise ValueError("Set AUTH_MODE=password before managing password accounts.")
    try:
        await set_password(Store(), email, password, reset=reset)
    finally:
        await close_clients()


def main() -> None:
    """Prompt for credentials on the controlling terminal so shell history contains no password."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["create", "reset"])
    parser.add_argument("email")
    args = parser.parse_args()
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        parser.error("Passwords differ.")
    try:
        asyncio.run(change_password(args.email, password, reset=args.operation == "reset"))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
