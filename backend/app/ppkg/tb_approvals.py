"""Partner decisions on the TB account mappings. Decisions are only ever added, never edited.

A decision is bound to the entry's content, so changing a mapping in the master makes it
pending again.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ppkg.models import TbMappingDecision
from app.ppkg.tb_accounts import load_master


def signature(entry: dict) -> str:
    parts = [entry[k] for k in ("account", "name", "type", "field_key", "side")]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def master_for(db: Session, workspace_id: str) -> dict:
    """The master with each entry's status taken from this workspace's latest decision."""
    master = load_master()
    latest: dict[tuple[str, str], TbMappingDecision] = {}
    for d in db.execute(select(TbMappingDecision).where(TbMappingDecision.workspace_id == workspace_id)
                        .order_by(TbMappingDecision.sequence)).scalars():
        latest[(d.account, d.signature)] = d
    for entry in master["accounts"]:
        entry["signature"] = signature(entry)
        d = latest.get((entry["account"], entry["signature"]))
        entry["approval_status"] = d.decision if d else "PENDING"
        entry["decided_by"] = str(d.decided_by_user_id) if d else None
        entry["decided_at"] = d.created_at if d else None
        entry["note"] = d.note if d else None
    return master


def unapproved(master: dict) -> list[str]:
    return [a["account"] for a in master["accounts"] if a["field_key"] and a["approval_status"] != "APPROVED"]
