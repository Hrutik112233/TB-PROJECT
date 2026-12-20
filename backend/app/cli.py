"""Operations CLI: bootstrap sites and users, run retention.

Examples (from backend/):
    python -m app.cli create-site --code WRD-01 --name "Wardha PHC" --pattern "WRD01-[0-9]{5}"
    python -m app.cli create-user --email admin@example.org --role admin --site WRD-01 --name "Site admin"
    python -m app.cli create-user --email res@example.org --role researcher --name "Researcher"
    python -m app.cli purge-audio

The password is read from TB_BOOTSTRAP_PASSWORD if set, otherwise prompted for.
"""

import argparse
import getpass
import os
import sys

from sqlalchemy import select

from . import constants as C
from .config import Settings
from .db import Base, make_engine, make_session_factory
from .models import Site, User
from .security import hash_password
from .services.retention import purge_expired_audio
from .services.storage import LocalObjectStore


def _session(settings: Settings):
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    return make_session_factory(engine)()


def cmd_create_site(args, settings: Settings) -> int:
    with _session(settings) as db:
        if db.scalar(select(Site).where(Site.code == args.code)):
            print(f"site {args.code} already exists", file=sys.stderr)
            return 1
        db.add(Site(code=args.code, name=args.name, region=args.region, patient_id_pattern=args.pattern))
        db.commit()
    print(f"created site {args.code}")
    return 0


def cmd_create_user(args, settings: Settings) -> int:
    password = os.environ.get("TB_BOOTSTRAP_PASSWORD") or getpass.getpass("password (min 12 chars): ")
    if len(password) < 12:
        print("password must be at least 12 characters", file=sys.stderr)
        return 1
    with _session(settings) as db:
        if db.scalar(select(User).where(User.email == args.email.lower())):
            print("user already exists", file=sys.stderr)
            return 1
        site_id = None
        if args.role != C.RESEARCHER:
            if not args.site:
                print("--site is required for non-researcher roles", file=sys.stderr)
                return 1
            site = db.scalar(select(Site).where(Site.code == args.site))
            if site is None:
                print(f"unknown site {args.site}", file=sys.stderr)
                return 1
            site_id = site.id
        db.add(User(email=args.email.lower(), password_hash=hash_password(password),
                    full_name=args.name, role=args.role, site_id=site_id))
        db.commit()
    print(f"created {args.role} {args.email}")
    return 0


def cmd_purge_audio(args, settings: Settings) -> int:
    store = LocalObjectStore(settings.storage_dir)
    with _session(settings) as db:
        n = purge_expired_audio(db, store, settings.retention_audio_days)
    print(f"purged {n} recordings older than {settings.retention_audio_days} days")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("create-site")
    s.add_argument("--code", required=True)
    s.add_argument("--name", required=True)
    s.add_argument("--region", default="")
    s.add_argument("--pattern", default=None, help="regex for pseudonymous patient IDs")
    s.set_defaults(fn=cmd_create_site)

    u = sub.add_parser("create-user")
    u.add_argument("--email", required=True)
    u.add_argument("--role", required=True, choices=C.ROLES)
    u.add_argument("--site", default=None)
    u.add_argument("--name", default="")
    u.set_defaults(fn=cmd_create_user)

    p = sub.add_parser("purge-audio")
    p.set_defaults(fn=cmd_purge_audio)

    args = ap.parse_args(argv)
    return args.fn(args, Settings())


if __name__ == "__main__":
    raise SystemExit(main())
