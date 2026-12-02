import os
from pathlib import Path
from urllib.parse import urlencode

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# The local cluster accepts Unix-socket connections inside a private directory.
socket_dir = Path(__file__).resolve().parents[3] / ".local" / "socket"
local_url = "postgresql+psycopg://devflow@/devflow?" + urlencode(
    {"host": str(socket_dir), "port": 5442}
)
database_url = os.environ.get("DATABASE_URL") or local_url
engine = create_engine(database_url, pool_pre_ping=True)
Session = sessionmaker(engine)
