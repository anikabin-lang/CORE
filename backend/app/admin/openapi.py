"""Print the application's OpenAPI document (``python -m app.admin.openapi``).

The frontend commits this snapshot (``frontend/openapi.json``) and generates its
typed client from it; CI fails if the snapshot is out of date. No database or
environment is needed: the schema is built from the routes alone.
"""

from __future__ import annotations

import json
import sys

from app.core.config import Settings
from app.main import create_app


def main() -> None:
    app = create_app(Settings(_env_file=None, app_env="test"))
    sys.stdout.write(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
