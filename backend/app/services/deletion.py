"""Safe deletion: removing a file never deletes a transaction that another statement still proves."""
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import BankStatement, ExtractionStaging, ProcessingJob, Transaction, TransactionSource, UploadedFile
from app.services import storage


def delete_file(db: Session, file: UploadedFile) -> dict:
    stats = {"statements": 0, "transactions_deleted": 0, "transactions_kept": 0}
    statements = list(db.scalars(select(BankStatement).where(BankStatement.file_id == file.file_id)))
    for st in statements:
        for txn in list(db.scalars(select(Transaction).where(Transaction.statement_id == st.statement_id))):
            other = db.scalar(select(TransactionSource).where(TransactionSource.transaction_id == txn.transaction_id,
                                                              TransactionSource.statement_id != st.statement_id)
                              .order_by(TransactionSource.created_at))
            if other:
                txn.statement_id = other.statement_id  # same account by construction (overlap matching is per account)
                other.match_type = "original"
                stats["transactions_kept"] += 1
            else:
                db.delete(txn)
                stats["transactions_deleted"] += 1
        db.flush()
        db.execute(delete(TransactionSource).where(TransactionSource.statement_id == st.statement_id))
        db.execute(delete(ExtractionStaging).where(ExtractionStaging.statement_id == st.statement_id))
        db.execute(delete(ProcessingJob).where(ProcessingJob.statement_id == st.statement_id))
        db.delete(st)
        stats["statements"] += 1
    db.flush()
    db.execute(delete(ExtractionStaging).where(ExtractionStaging.file_id == file.file_id))
    path = file.file_path
    db.delete(file)
    db.flush()
    stats["_file_path"] = path  # caller removes the blob only after the DB commit succeeds
    return stats


def remove_blob(path: str) -> None:
    storage.delete(path)
