"""Who may see which case.

Every member of a workspace (owner, admin, analyst, reviewer, viewer) sees every case of that workspace; their role
decides what they may do inside a case. A case of another workspace is never visible, whatever the role: that is
checked before any of this. case_members records who created (and, before every member saw every case, who was
given) a case; it feeds the creator filter and the member case counts.
"""
import uuid

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.models import Case, CaseMember


def sees_all_cases(ctx) -> bool:
    return ctx.can("view_all_cases")


def is_case_member(db: Session, case_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    return db.scalar(select(exists().where(CaseMember.case_id == case_id, CaseMember.user_id == user_id)))


def can_open(db: Session, ctx, case: Case) -> bool:
    if case.workspace_id != ctx.workspace_id:
        return False
    return sees_all_cases(ctx) or is_case_member(db, case.case_id, ctx.user.user_id)


def visible_filter(ctx):
    """WHERE clause for the cases this user may see (to be combined with the workspace filter)."""
    if sees_all_cases(ctx):
        return Case.workspace_id == ctx.workspace_id
    return Case.case_id.in_(select(CaseMember.case_id).where(CaseMember.user_id == ctx.user.user_id))


def involving_user(user_id: uuid.UUID):
    """Cases a given user created or is a member of (the admin's per-user view)."""
    return or_(Case.created_by == user_id, Case.case_id.in_(select(CaseMember.case_id).where(CaseMember.user_id == user_id)))
