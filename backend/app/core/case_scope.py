"""Session-level case isolation (defence in depth on top of the database constraints).

When a session is bound to a case (`set_case_scope`), then:
  * every ORM SELECT / UPDATE / DELETE touching a case-scoped table — including joins, subqueries,
    counts, column selects and `Session.get` — gets `case_id = :case` added automatically;
  * every new case-scoped row without a case_id receives the session's case; a row carrying a
    different case_id, or an existing row whose case_id is changed, makes the flush fail.

The API binds the session in the `X-Case-ID` dependency (`app.core.deps.get_case_context`); Celery tasks bind
it from the job's case before any processing (`app.services.pipeline`). Code that legitimately spans cases
(case list, retention, stale-job recovery) uses an unbound session. Raw SQL is not covered and must filter
case_id itself (see transfers.candidate_pairs and the /changes stamp).
"""
from __future__ import annotations

import uuid

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, with_loader_criteria

SCOPE_KEY = "case_id"


class CaseScopeViolation(RuntimeError):
    pass


def case_models() -> tuple:
    from app.models import (
        AccountHolder, BankAccount, BankStatement, CategorySuggestion, ClassificationCache, ExtractionStaging, ManualReviewItem,
        PersonalInformation, ProcessingJob, Transaction, TransactionClassification, TransactionSource, TransferMatch, UploadBatch,
        UploadedFile,
    )
    return (PersonalInformation, BankAccount, AccountHolder, UploadBatch, UploadedFile, BankStatement, Transaction, TransactionSource,
            TransferMatch, TransactionClassification, CategorySuggestion, ClassificationCache, ProcessingJob, ExtractionStaging,
            ManualReviewItem)


_MODELS: tuple | None = None


def _models() -> tuple:
    global _MODELS
    if _MODELS is None:
        _MODELS = case_models()
    return _MODELS


def set_case_scope(db: Session, case_id: uuid.UUID | str | None) -> None:
    """Bind (or with None, unbind) the session to one case."""
    if case_id is None:
        db.info.pop(SCOPE_KEY, None)
    else:
        db.info[SCOPE_KEY] = case_id if isinstance(case_id, uuid.UUID) else uuid.UUID(str(case_id))


def current_case(db: Session, required: bool = True) -> uuid.UUID | None:
    case_id = db.info.get(SCOPE_KEY)
    if case_id is None and required:
        raise CaseScopeViolation("This operation must run inside a case (no case bound to the session)")
    return case_id


@event.listens_for(Session, "do_orm_execute")
def _restrict_to_case(state) -> None:
    case_id = state.session.info.get(SCOPE_KEY)
    if case_id is None or not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get("skip_case_scope"):
        return
    opts = [with_loader_criteria(m, lambda cls: cls.case_id == case_id, include_aliases=True) for m in _models()]
    state.statement = state.statement.options(*opts)


@event.listens_for(Session, "before_flush")
def _stamp_and_verify(session: Session, _ctx, _instances) -> None:
    case_id = session.info.get(SCOPE_KEY)
    models = _models()
    for obj in session.new:
        if not isinstance(obj, models):
            continue
        if obj.case_id is None:
            if case_id is None:
                continue  # the NOT NULL constraint reports it
            obj.case_id = case_id
        elif case_id is not None and obj.case_id != case_id:
            raise CaseScopeViolation(f"{type(obj).__name__} belongs to another case than the one being processed")
    for obj in session.dirty:
        if isinstance(obj, models):
            hist = inspect(obj).attrs.case_id.history
            if hist.deleted and hist.added and hist.deleted[0] is not None and hist.deleted[0] != hist.added[0]:
                raise CaseScopeViolation(f"{type(obj).__name__}: moving a record to another case is not allowed")
