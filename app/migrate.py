"""`python -m app.migrate` — apply database migrations from the CLI."""
from . import config, db


def main() -> None:
    config.ensure_dirs()
    applied = db.run_migrations()
    if applied:
        print("Applied migrations:", ", ".join(applied))
    else:
        print("Database already up to date.")


if __name__ == "__main__":
    main()
