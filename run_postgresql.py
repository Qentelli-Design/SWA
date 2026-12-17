"""Run a local PostgreSQL connectivity check, pipeline or dashboard securely."""
import argparse
from getpass import getpass
import os
from pathlib import Path
import subprocess
import sys

from pg_backend import pg_connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "load", "app"])
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    os.environ["SWA_DATABASE_BACKEND"] = "postgresql"
    # Explicit account selection prevents accidentally using the superuser.
    for role in (("loader", "reader") if args.action == "check" else
                 ("loader",) if args.action == "load" else ("reader",)):
        os.environ["SWA_PG_USER"] = "swa_" + role
        os.environ["SWA_PG_PASSWORD"] = getpass(f"Enter password for swa_{role}: ")
        if not os.environ["SWA_PG_PASSWORD"]:
            raise SystemExit("Password cannot be blank.")
        if args.action == "check":
            conn = pg_connect(role)
            try:
                with conn.cursor() as cur:
                    cur.execute("""SELECT current_database(), current_user,
                        has_schema_privilege(current_user, 'public', 'USAGE'),
                        has_schema_privilege(current_user, 'public', 'CREATE')""")
                    db, user, usage, can_create = cur.fetchone()
                    if not usage or can_create != (role == "loader"):
                        raise SystemExit(f"{user}: incorrect schema privileges.")
                    print(f"SUCCESS: {user} connected to {db}; schema create = {can_create}")
            finally:
                conn.close()
    if args.action == "check":
        print("PostgreSQL connection and role checks passed.")
        return
    command = ([sys.executable, "data_pipeline.py"] if args.action == "load" else
               [sys.executable, "-m", "streamlit", "run", "app.py"])
    try:
        raise SystemExit(subprocess.call(command))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
