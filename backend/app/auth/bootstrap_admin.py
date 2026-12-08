"""One-time controlled bootstrap for the first application ADMIN."""

import sys

from app.config import get_settings
from app.database.session import create_database_engine, create_session_factory
from app.users.service import bootstrap_first_admin


def main() -> int:
    settings = get_settings()
    if (
        not settings.bootstrap_admin_email
        or settings.bootstrap_admin_password is None
        or not settings.bootstrap_admin_display_name
    ):
        print(
            "Set BOOTSTRAP_ADMIN_EMAIL, BOOTSTRAP_ADMIN_PASSWORD and "
            "BOOTSTRAP_ADMIN_DISPLAY_NAME in the local environment.",
            file=sys.stderr,
        )
        return 2

    engine = create_database_engine(settings.database_url)
    try:
        factory = create_session_factory(engine)
        with factory() as session:
            bootstrap_first_admin(
                session,
                settings.bootstrap_admin_email,
                settings.bootstrap_admin_password.get_secret_value(),
                settings.bootstrap_admin_display_name,
            )
        print("Initial ADMIN account created.")
        return 0
    except Exception as error:
        print(f"ADMIN bootstrap failed: {type(error).__name__}.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
