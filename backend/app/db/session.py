import os
from pathlib import Path
from urllib.parse import urlencode

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

state = Path(__file__).resolve().parents[3] / ".local"
database_url = os.environ.get("DATABASE_URL")
if not database_url:
    if os.name == "nt":
        # Keep the private cluster password out of child process environments.
        key = state / "postgres-win.key"
        database_url = URL.create(
            "postgresql+psycopg",
            username="devflow",
            host="127.0.0.1",
            port=5442,
            database="postgres",
            password=key.read_text(encoding="ascii").strip() if key.exists() else None,
        )
    else:
        database_url = "postgresql+psycopg://devflow@/devflow?" + urlencode(
            {"host": str(state / "socket"), "port": 5442}
        )
engine = create_engine(database_url, pool_pre_ping=True)
Session = sessionmaker(engine)
