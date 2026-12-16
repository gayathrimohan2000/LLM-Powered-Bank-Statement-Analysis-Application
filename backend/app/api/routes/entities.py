import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.common import get_in_workspace, page_params, paginate
from app.core.crypto import decrypt, encrypt, fingerprint, mask, mask_pan, normalize_pan
from app.core.deps import WorkspaceContext, require_case
from app.db.session import get_db
from app.models import (
    AccountHolder, Bank, BankAccount, BankStatement, PersonalInformation, Transaction, UploadedFile,
)
from app.schemas.api import (
    AccountOut, AccountUpdate, HolderCreate, HolderOut, Page, PersonOut, PersonUpdate, StatementOut,
)
from app.services import audit
from app.services.ingestion import link_holder, normalize_name

router = APIRouter(tags=["Personal information, accounts & statements"])


def person_out(db: Session, p: PersonalInformation) -> PersonOut:
    n = db.scalar(select(func.count()).select_from(AccountHolder).where(AccountHolder.person_id == p.person_id,
                                                                       AccountHolder.verification_status != "rejected"))
    return PersonOut(person_id=p.person_id, full_name=p.full_name, pan_masked=mask_pan(decrypt(p.pan_number)), date_of_birth=p.date_of_birth,
                     address=p.address, email=p.email, mobile_number=p.mobile_number, verification_status=p.verification_status,
                     account_count=n or 0, created_at=p.created_at, updated_at=p.updated_at)


def account_out(db: Session, a: BankAccount) -> AccountOut:
    bank = db.get(Bank, a.bank_id)
    holders = [HolderOut(holder_id=h.holder_id, person_id=h.person_id, full_name=p.full_name, ownership_type=h.ownership_type,
                         verification_status=h.verification_status)
               for h, p in db.execute(select(AccountHolder, PersonalInformation).join(
                   PersonalInformation, PersonalInformation.person_id == AccountHolder.person_id).where(AccountHolder.account_id == a.account_id))]
    return AccountOut(account_id=a.account_id, bank_id=a.bank_id, bank_name=bank.bank_name,
                      account_number_masked=mask(decrypt(a.account_number)) or (f"XXXX{a.account_last4}" if a.account_last4 else None),
                      is_masked=a.is_masked, account_type=a.account_type, customer_id=a.customer_id, branch_name=a.branch_name,
                      ifsc_code=a.ifsc_code, currency=a.currency, verification_status=a.verification_status, holders=holders,
                      statement_count=db.scalar(select(func.count()).select_from(BankStatement).where(BankStatement.account_id == a.account_id)) or 0,
                      transaction_count=db.scalar(select(func.count()).select_from(Transaction).where(Transaction.account_id == a.account_id)) or 0,
                      created_at=a.created_at)


# ------------------------------------------------------------------ persons

@router.get("/persons", response_model=Page[PersonOut], tags=["Personal information, accounts & statements"])
def list_persons(search: str | None = None, verification_status: str | None = None, pg=Depends(page_params),
                 ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    q = select(PersonalInformation).where(PersonalInformation.workspace_id == ctx.workspace_id)
    if search:
        q = q.where(or_(PersonalInformation.full_name.ilike(f"%{search}%"), PersonalInformation.email.ilike(f"%{search}%")))
    if verification_status:
        q = q.where(PersonalInformation.verification_status == verification_status)
    items, total = paginate(db, q.order_by(PersonalInformation.full_name), *pg)
    return Page(items=[person_out(db, p) for p in items], total=total, page=pg[0], page_size=pg[1])


@router.get("/persons/{person_id}", response_model=PersonOut)
def get_person(person_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return person_out(db, get_in_workspace(db, PersonalInformation, person_id, ctx.workspace_id))


@router.get("/persons/{person_id}/accounts", response_model=list[AccountOut])
def person_accounts(person_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    get_in_workspace(db, PersonalInformation, person_id, ctx.workspace_id)
    accs = db.scalars(select(BankAccount).join(AccountHolder, AccountHolder.account_id == BankAccount.account_id)
                      .where(AccountHolder.person_id == person_id, AccountHolder.verification_status != "rejected"))
    return [account_out(db, a) for a in accs]


@router.patch("/persons/{person_id}", response_model=PersonOut, summary="Correct personal details (marks the record verified)")
def update_person(person_id: uuid.UUID, body: PersonUpdate, ctx: WorkspaceContext = Depends(require_case("review")), db: Session = Depends(get_db)):
    p = get_in_workspace(db, PersonalInformation, person_id, ctx.workspace_id)
    fields = ["full_name", "date_of_birth", "address", "email", "mobile_number", "verification_status"]
    before = audit.snapshot(p, fields)
    data = body.model_dump(exclude_unset=True)
    if "pan_number" in data:
        raw_pan = data.pop("pan_number")
        pan = normalize_pan(raw_pan)
        if raw_pan and not pan:
            raise HTTPException(422, "Invalid PAN format")
        fp = fingerprint("pan", ctx.workspace_id, pan) if pan else None
        if fp and db.scalar(select(PersonalInformation).where(PersonalInformation.workspace_id == ctx.workspace_id,
                                                              PersonalInformation.pan_fingerprint == fp,
                                                              PersonalInformation.person_id != person_id)):
            raise HTTPException(409, "Another person already has this PAN; merge them from Manual Review")
        p.pan_number, p.pan_fingerprint = encrypt(pan), fp
    for k, v in data.items():
        setattr(p, k, v)
    if "full_name" in data:
        p.normalized_name = normalize_name(p.full_name)
    if "verification_status" not in data:
        p.verification_status = "verified"
    audit.log_ctx(db, ctx, "person.update", entity_type="person", entity_id=person_id, before=before, after=audit.snapshot(p, fields))
    db.commit()
    return person_out(db, p)


@router.post("/persons/{person_id}/reveal", summary="Reveal the full PAN (admin only, audited)")
def reveal_person(person_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("reveal_sensitive")), db: Session = Depends(get_db)):
    p = get_in_workspace(db, PersonalInformation, person_id, ctx.workspace_id)
    audit.log_ctx(db, ctx, "person.reveal_pan", entity_type="person", entity_id=person_id)
    db.commit()
    return {"pan_number": decrypt(p.pan_number)}


# ------------------------------------------------------------------ banks / accounts

@router.get("/banks")
def list_banks(ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    rows = db.execute(select(Bank, func.count(BankAccount.account_id)).join(BankAccount, BankAccount.bank_id == Bank.bank_id)
                      .where(BankAccount.workspace_id == ctx.workspace_id).group_by(Bank.bank_id).order_by(Bank.bank_name))
    return [{"bank_id": b.bank_id, "bank_name": b.bank_name, "bank_code": b.bank_code, "account_count": n} for b, n in rows]


@router.get("/accounts", response_model=Page[AccountOut])
def list_accounts(bank_id: uuid.UUID | None = None, person_id: uuid.UUID | None = None, verification_status: str | None = None,
                  pg=Depends(page_params), ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    q = select(BankAccount).where(BankAccount.workspace_id == ctx.workspace_id)
    if bank_id:
        q = q.where(BankAccount.bank_id == bank_id)
    if person_id:
        q = q.where(BankAccount.account_id.in_(select(AccountHolder.account_id).where(AccountHolder.person_id == person_id)))
    if verification_status:
        q = q.where(BankAccount.verification_status == verification_status)
    items, total = paginate(db, q.order_by(BankAccount.created_at), *pg)
    return Page(items=[account_out(db, a) for a in items], total=total, page=pg[0], page_size=pg[1])


@router.get("/accounts/{account_id}", response_model=AccountOut)
def get_account(account_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    return account_out(db, get_in_workspace(db, BankAccount, account_id, ctx.workspace_id))


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(account_id: uuid.UUID, body: AccountUpdate, ctx: WorkspaceContext = Depends(require_case("review")), db: Session = Depends(get_db)):
    a = get_in_workspace(db, BankAccount, account_id, ctx.workspace_id)
    fields = ["account_type", "branch_name", "customer_id", "currency", "verification_status"]
    before = audit.snapshot(a, fields)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(a, k, v)
    audit.log_ctx(db, ctx, "account.update", entity_type="account", entity_id=account_id, before=before, after=audit.snapshot(a, fields))
    db.commit()
    return account_out(db, a)


@router.post("/accounts/{account_id}/holders", response_model=AccountOut, summary="Link a (joint) holder to an account")
def add_holder(account_id: uuid.UUID, body: HolderCreate, ctx: WorkspaceContext = Depends(require_case("review")), db: Session = Depends(get_db)):
    a = get_in_workspace(db, BankAccount, account_id, ctx.workspace_id)
    p = get_in_workspace(db, PersonalInformation, body.person_id, ctx.workspace_id)
    h = link_holder(db, ctx.workspace_id, p, a, body.ownership_type, "verified")
    h.verification_status = "verified"
    audit.log_ctx(db, ctx, "account.holder_add", entity_type="account", entity_id=account_id, after={"person_id": p.person_id})
    db.commit()
    return account_out(db, a)


@router.delete("/accounts/{account_id}/holders/{holder_id}", response_model=AccountOut)
def remove_holder(account_id: uuid.UUID, holder_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("review")), db: Session = Depends(get_db)):
    a = get_in_workspace(db, BankAccount, account_id, ctx.workspace_id)
    h = db.get(AccountHolder, holder_id)
    if not h or h.account_id != a.account_id:
        raise HTTPException(404, "Holder not found")
    h.verification_status = "rejected"
    audit.log_ctx(db, ctx, "account.holder_reject", entity_type="account", entity_id=account_id, after={"person_id": h.person_id})
    db.commit()
    return account_out(db, a)


@router.post("/accounts/{account_id}/reveal", summary="Reveal the full account number (admin only, audited)")
def reveal_account(account_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("reveal_sensitive")), db: Session = Depends(get_db)):
    a = get_in_workspace(db, BankAccount, account_id, ctx.workspace_id)
    audit.log_ctx(db, ctx, "account.reveal_number", entity_type="account", entity_id=account_id)
    db.commit()
    return {"account_number": decrypt(a.account_number)}


# ------------------------------------------------------------------ statements

def _statement_query(ws):
    return (select(BankStatement, UploadedFile.file_name, Bank.bank_name, BankAccount.account_last4)
            .join(UploadedFile, UploadedFile.file_id == BankStatement.file_id)
            .join(BankAccount, BankAccount.account_id == BankStatement.account_id)
            .join(Bank, Bank.bank_id == BankAccount.bank_id).where(BankStatement.workspace_id == ws))


def _statement_out(row) -> StatementOut:
    st, fname, bank, last4 = row
    return StatementOut(**{c: getattr(st, c) for c in StatementOut.model_fields if hasattr(st, c)}, file_name=fname, bank_name=bank,
                        account_last4=last4)


@router.get("/statements", response_model=Page[StatementOut])
def list_statements(account_id: uuid.UUID | None = None, file_id: uuid.UUID | None = None, bank_id: uuid.UUID | None = None,
                    pg=Depends(page_params), ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    q = _statement_query(ctx.workspace_id)
    if bank_id:
        q = q.where(BankStatement.account_id.in_(select(BankAccount.account_id).where(
            BankAccount.workspace_id == ctx.workspace_id, BankAccount.bank_id == bank_id)))
    if account_id:
        q = q.where(BankStatement.account_id == account_id)
    if file_id:
        q = q.where(BankStatement.file_id == file_id)
    q = q.order_by(BankStatement.start_date.desc().nulls_last())
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    rows = db.execute(q.limit(pg[1]).offset((pg[0] - 1) * pg[1])).all()
    return Page(items=[_statement_out(r) for r in rows], total=total, page=pg[0], page_size=pg[1])


@router.get("/statements/{statement_id}", response_model=StatementOut)
def get_statement(statement_id: uuid.UUID, ctx: WorkspaceContext = Depends(require_case("view")), db: Session = Depends(get_db)):
    row = db.execute(_statement_query(ctx.workspace_id).where(BankStatement.statement_id == statement_id)).first()
    if not row:
        raise HTTPException(404, "Statement not found")
    return _statement_out(row)
