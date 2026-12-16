import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_in_workspace, page_params, scope_params
from app.core.deps import WorkspaceContext, require_case
from app.db.session import get_db
from app.models import (
    Bank, BankAccount, BankStatement, ManualReviewItem, Transaction, TransactionClassification, TransactionSource, TransferMatch,
    UploadedFile,
)
from app.schemas.api import (
    ClassificationOut, JobOut, ManualClassifyIn, Page, ReclassifyIn, SourceOut, TransactionDetail, TransactionOut,
)
from app.services import audit, classification
from app.services.analytics import Scope, base_query
from app.api.routes.files import start_job
from app.workers.tasks import create_job

router = APIRouter(prefix="/transactions", tags=["Transactions & classification"])

SORTS = {"date": "transaction_date", "amount": "amount", "description": "description", "category": "category_name",
         "confidence": "confidence_score"}


def _row_out(r) -> TransactionOut:
    return TransactionOut(**{k: r[k] for k in TransactionOut.model_fields if k in r.keys()})


def scoped_rows(ws, s: Scope, sort: str, order: str):
    b = base_query(ws, s).subquery()
    col = getattr(b.c, SORTS.get(sort, "transaction_date"))
    q = (select(b, Bank.bank_name, BankAccount.account_last4).select_from(b)
         .join(BankAccount, BankAccount.account_id == b.c.account_id).join(Bank, Bank.bank_id == BankAccount.bank_id)
         .order_by(col.desc().nulls_last() if order == "desc" else col.asc().nulls_last(), b.c.transaction_id))
    return b, q


@router.get("", response_model=Page[TransactionOut], summary="Search transactions (server-side filters, sorting, pagination)")
def list_transactions(s: Scope = Depends(scope_params), sort: str = Query("date", pattern="^(date|amount|description|category|confidence)$"),
                      order: str = Query("desc", pattern="^(asc|desc)$"), pg=Depends(page_params),
                      ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    b, q = scoped_rows(ctx.workspace_id, s, sort, order)
    total = db.scalar(select(func.count()).select_from(b))
    rows = db.execute(q.limit(pg[1]).offset((pg[0] - 1) * pg[1])).mappings().all()
    return Page(items=[_row_out(r) for r in rows], total=total, page=pg[0], page_size=pg[1])


@router.get("/{transaction_id}", response_model=TransactionDetail, summary="Transaction with original source rows, classification history and transfer link")
def get_transaction(transaction_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    txn = get_in_workspace(db, Transaction, transaction_id, ctx.workspace_id)
    b, q = scoped_rows(ctx.workspace_id, Scope(), "date", "desc")
    row = db.execute(q.where(b.c.transaction_id == transaction_id)).mappings().first()
    sources = [SourceOut(source_id=src.source_id, statement_id=src.statement_id, file_name=fname, source_row_number=src.source_row_number,
                         source_page_number=src.source_page_number, match_type=src.match_type, original_record=src.original_record)
               for src, fname in db.execute(select(TransactionSource, UploadedFile.file_name)
                                            .join(BankStatement, BankStatement.statement_id == TransactionSource.statement_id)
                                            .join(UploadedFile, UploadedFile.file_id == BankStatement.file_id)
                                            .where(TransactionSource.transaction_id == txn.transaction_id)
                                            .order_by(TransactionSource.created_at))]
    history = db.scalars(select(TransactionClassification).where(TransactionClassification.transaction_id == txn.transaction_id)
                         .order_by(TransactionClassification.classified_at.desc()))
    tm = db.scalar(select(TransferMatch).where((TransferMatch.debit_transaction_id == txn.transaction_id) |
                                               (TransferMatch.credit_transaction_id == txn.transaction_id),
                                               TransferMatch.verification_status != "rejected"))
    transfer = None
    if tm:
        transfer = {"transfer_id": str(tm.transfer_id), "status": tm.verification_status, "reason": tm.matching_reason,
                    "counterpart_transaction_id": str(tm.credit_transaction_id if tm.debit_transaction_id == txn.transaction_id else tm.debit_transaction_id)}
    return TransactionDetail(transaction=_row_out(row), sources=sources,
                             classifications=[ClassificationOut.model_validate(c) for c in history], transfer=transfer)


@router.post("/{transaction_id}/classification", response_model=ClassificationOut,
             summary="Manually set the category (becomes the current, manually verified classification)")
def classify_manual(transaction_id: uuid.UUID, body: ManualClassifyIn, ctx: WorkspaceContext = Depends(require_case("classify")),
                    db: Session = Depends(get_db)):
    txn = get_in_workspace(db, Transaction, transaction_id, ctx.workspace_id)
    try:
        c = classification.manual_classify(db, ctx.workspace_id, txn, body.category_id, body.subcategory_id, body.merchant,
                                           ctx.user.user_id, body.note)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    for item in db.scalars(select(ManualReviewItem).where(ManualReviewItem.workspace_id == ctx.workspace_id,
                                                          ManualReviewItem.entity_id == transaction_id,
                                                          ManualReviewItem.review_type == "low_confidence_classification",
                                                          ManualReviewItem.status == "pending")):
        item.status, item.resolved_by, item.resolution = "corrected", ctx.user.user_id, {"action": "manual_classification"}
    audit.log_ctx(db, ctx, "transaction.classify_manual", entity_type="transaction", entity_id=transaction_id,
                  after=body.model_dump())
    db.commit()
    return ClassificationOut.model_validate(c)


@router.post("/reclassify", response_model=JobOut, status_code=202,
             summary="Queue AI categorisation for unclassified (or selected) transactions; manual ones are never touched")
def reclassify(body: ReclassifyIn, ctx: WorkspaceContext = Depends(require_case("classify")), db: Session = Depends(get_db)):
    if body.include_ai_classified:
        q = select(TransactionClassification).join(Transaction, Transaction.transaction_id == TransactionClassification.transaction_id).where(
            Transaction.workspace_id == ctx.workspace_id, TransactionClassification.is_current.is_(True),
            TransactionClassification.manually_verified.is_(False))
        if body.transaction_ids:
            q = q.where(Transaction.transaction_id.in_(body.transaction_ids))
        if body.statement_id:
            q = q.where(Transaction.statement_id == body.statement_id)
        for c in db.scalars(q):
            c.is_current = False  # history is kept; the AI will write a new current row
    job = create_job(db, ctx.workspace_id, "classification", statement_id=body.statement_id)
    audit.log_ctx(db, ctx, "classification.requeue", entity_type="job", entity_id=job.job_id, after=body.model_dump())
    start_job(db, job)
    return JobOut.model_validate(job)
