"""Container readiness check using only the Python standard library."""

import os
import sys
from urllib.error import URLError
from urllib.request import Request, urlopen


def main() -> int:
    host = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",")[0].strip()
    request = Request("http://127.0.0.1:8000/api/v1/health", headers={"Host": host})
    try:
        with urlopen(request, timeout=32) as response:
            return 0 if response.status == 200 else 1
    except (URLError, TimeoutError, OSError):
        return 1


if __name__ == "__main__":
    sys.exit(main())
