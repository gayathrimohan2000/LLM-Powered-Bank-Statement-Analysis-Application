"""Initial category taxonomy, created for every new workspace.

These are *descriptions for the LLM*, not keyword rules: the model reads the
descriptions and decides. ``allowed_direction`` is a validation constraint.
"""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AIModelSetting, Category, Subcategory

# name, type, allowed_direction, description, [(subcategory, description)]
TAXONOMY = [
    ("Education", "expense", "debit", "School, college, tuition, coaching, courses, books and exam fees.",
     [("School Fees", None), ("College Fees", None), ("Tuition & Coaching", None), ("Online Courses", None), ("Books & Stationery", None)]),
    ("Grocery", "expense", "debit", "Food and household supplies for home from supermarkets, kirana stores and grocery apps.",
     [("Supermarket", None), ("Kirana Store", None), ("Online Grocery", None), ("Dairy & Vegetables", None)]),
    ("Healthcare", "expense", "debit", "Hospitals, clinics, doctors, diagnostics, pharmacies and medicines.",
     [("Hospital", None), ("Pharmacy", None), ("Diagnostics", None), ("Doctor Consultation", None)]),
    ("Shopping", "expense", "debit", "Retail purchases of goods: clothing, electronics, e-commerce, home goods.",
     [("Online Shopping", None), ("Clothing", None), ("Electronics", None), ("Home & Furniture", None)]),
    ("Food & Dining", "expense", "debit", "Restaurants, cafes, food delivery and takeaway.",
     [("Restaurants", None), ("Food Delivery", None), ("Cafes", None)]),
    ("Transportation", "expense", "debit", "Daily commuting: fuel, cabs, metro, parking, tolls, vehicle service.",
     [("Fuel", None), ("Cab & Ride Hailing", None), ("Public Transport", None), ("Tolls & Parking", None), ("Vehicle Maintenance", None)]),
    ("Travel", "expense", "debit", "Trips: flights, trains, hotels, holiday packages, travel agents.",
     [("Flights", None), ("Train", None), ("Hotels", None), ("Holiday Packages", None)]),
    ("Entertainment", "expense", "debit", "Movies, streaming subscriptions, events, gaming, leisure.",
     [("Streaming Subscriptions", None), ("Movies & Events", None), ("Gaming", None)]),
    ("Housing & Rent", "expense", "debit", "Rent, maintenance charges, society fees, home repairs.",
     [("Rent", None), ("Maintenance & Society", None), ("Home Repairs", None)]),
    ("Utilities", "expense", "debit", "Electricity, water, gas, mobile, broadband, DTH bills and recharges.",
     [("Electricity", None), ("Mobile & Internet", None), ("Water", None), ("Gas", None), ("DTH & Cable", None)]),
    ("Salary", "income", "credit", "Salary, wages, bonus or stipend credited by an employer.",
     [("Monthly Salary", None), ("Bonus", None), ("Reimbursement", None)]),
    ("Business", "business", "both", "Business receipts from customers and payments to suppliers or vendors.",
     [("Customer Receipts", None), ("Supplier Payments", None), ("Professional Fees", None)]),
    ("Investments", "investment", "both", "Mutual funds, SIPs, stocks, fixed deposits, bonds, and their redemptions or dividends.",
     [("Mutual Funds & SIP", None), ("Stocks", None), ("Fixed Deposit", None), ("Dividends & Interest", None)]),
    ("Insurance", "expense", "both", "Insurance premiums (debit) and claim settlements (credit).",
     [("Life Insurance", None), ("Health Insurance", None), ("Vehicle Insurance", None)]),
    ("Loan & EMI", "liability", "both", "Loan EMIs, credit card bill payments (debit) and loan disbursements (credit; not income).",
     [("Home Loan", None), ("Personal Loan", None), ("Vehicle Loan", None), ("Credit Card Payment", None), ("Loan Disbursement", None)]),
    ("Government & Tax", "expense", "both", "Income tax, GST, property tax, challans, government fees, and tax refunds.",
     [("Income Tax", None), ("GST", None), ("Property Tax", None), ("Government Fees", None), ("Tax Refund", None)]),
    ("Cash Withdrawal", "cash", "debit", "ATM or branch cash withdrawals.", [("ATM", None), ("Branch Withdrawal", None)]),
    ("Cash Deposit", "cash", "credit", "Cash deposited at branch or cash-deposit machine.", [("Branch Deposit", None), ("CDM Deposit", None)]),
    ("Personal Transfers", "transfer", "both", "Money sent to or received from individuals (family, friends) or own accounts.",
     [("Family & Friends", None), ("Self Transfer", None)]),
    ("Donations", "expense", "debit", "Charity, religious offerings, NGO donations.", [("Charity", None), ("Religious", None)]),
    ("Refunds", "refund", "credit", "Refunds, reversals and cashback for earlier purchases.", [("Purchase Refund", None), ("Cashback", None), ("Reversal", None)]),
    ("Bank Charges", "expense", "debit", "Bank fees, service charges, penalties, SMS charges, interest charged, taxes on fees.",
     [("Service Charges", None), ("Penalty", None), ("Interest Charged", None)]),
    ("Uncategorized", "neutral", "both", "Purpose cannot be determined from the available information.", []),
]


def seed_workspace(db: Session, workspace_id) -> None:
    existing = {c.lower() for c in db.scalars(select(Category.category_name).where(Category.workspace_id == workspace_id))}
    for name, ctype, direction, desc, subs in TAXONOMY:
        if name.lower() in existing:
            continue
        cat = Category(workspace_id=workspace_id, category_name=name, category_type=ctype, allowed_direction=direction,
                       description=desc, is_active=True, is_system=True)
        db.add(cat)
        db.flush()
        for sub, sdesc in subs:
            db.add(Subcategory(category_id=cat.category_id, subcategory_name=sub, description=sdesc))
    if not db.scalar(select(AIModelSetting).where(AIModelSetting.workspace_id == workspace_id)):
        s = get_settings()
        db.add(AIModelSetting(workspace_id=workspace_id, model_name=s.default_llm_model, temperature=Decimal("0"),
                              request_timeout_seconds=s.llm_timeout_seconds, max_retries=s.llm_max_retries))
    db.flush()
