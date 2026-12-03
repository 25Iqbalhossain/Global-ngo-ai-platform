"""Additive tenancy migration for an existing PlatformDB.

Usage: python scripts/migrate_saas_tenancy.py --db data/platform/platform.db --dry-run
The migration is idempotent. Rollback only removes the newly-added SaaS tables; it intentionally
does not remove tenant_id columns, because SQLite column removal requires a destructive rebuild.
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

TABLES = ("tenants", "memberships", "connections", "tenant_agents", "semantic_layers", "usage_metering", "invites")


def migrate(path: Path, dry_run: bool = False, rollback: bool = False) -> list[str]:
    actions: list[str] = []
    with sqlite3.connect(path) as c:
        if rollback:
            for t in TABLES:
                action = f"DROP TABLE IF EXISTS {t}"
                actions.append(action)
                if not dry_run: c.execute(action)
            return actions
        actions.append("create SaaS tables and add tenant_id DEFAULT 1 columns if absent")
        if not dry_run:
            from gateway.platform_db import PlatformDB
            PlatformDB(path)
    return actions


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True, type=Path)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--rollback", action="store_true")
    for action in migrate(**vars(p.parse_args())):
        print(action)
