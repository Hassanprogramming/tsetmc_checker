"""Create a local .env without overwriting existing configuration."""

import os
import secrets
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    content = (root / ".env.example").read_text(encoding="utf-8")
    content = content.replace(
        "replace-with-a-random-secret-at-least-50-characters-long", secrets.token_urlsafe(64)
    ).replace("replace-with-a-random-database-password", secrets.token_urlsafe(32))
    try:
        descriptor = os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as target:
            target.write(content)
        print("Created .env with generated local secrets")
    except FileExistsError:
        print("Keeping existing .env")


if __name__ == "__main__":
    main()
