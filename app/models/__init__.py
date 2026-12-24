from app.models.ai_accountant import AIChatMessage, AIChatSession, AIProposal, AIReviewSample
from app.models.ai_usage import AIUsageEvent
from app.models.api_key import ApiKey
from app.models.app_setting import AppSetting
from app.models.digest_setting import DigestSetting
from app.models.pending_time_entry import PendingTimeEntry
from app.models.account import Account, AccountLevel
from app.models.company import Company
from app.models.company_profile import CompanyProfile
from app.models.audit_log import AuditLog, IntegrityCheck, TransactionVersion
from app.models.bank_statement import BankStatement, BankStatementRow
from app.models.budget import BudgetLimit
from app.models.commitment import Commitment, CommitmentEvent
from app.models.personal_holding import PersonalHolding
from app.models.adjustment import Adjustment
from app.models.credit_note import CreditNote
from app.models.employee_pay import EmployeePayProfile
from app.models.entity import Entity, TransactionEntity
from app.models.equity import EquityEvent, Shareholding
from app.models.exchange_rate import ExchangeRate
from app.models.learned_preference import LearnedPreference
from app.models.messenger import MessengerLink, MessengerOutbox, MessengerSignIn, MessengerUpdate
from app.models.support import SupportMessage, SupportThread
from app.models.mobile_device import MobileDevice
from app.models.mobile_turn import MobileTurn
from app.models.mobile_upload import MobileUpload
from app.models.fixed_asset import FixedAsset, FixedAssetDepreciation
from app.models.goods_receipt import GoodsReceipt, GoodsReceiptLine
from app.models.invoice import Invoice
from app.models.invoice_item import InvoiceItem
from app.models.invoice_email import InvoiceEmail
from app.models.document_email import DocumentEmail
from app.models.savings_goal import SavingsGoal
from app.models.proactive_review import ProactiveReview, ProactiveReviewSeen
from app.models.household_invite import HouseholdInvite
from app.models.statement_mail import StatementMailMessage
from app.models.migration import MigrationBatch, MigrationPendingRecord
from app.models.notification import Notification, Reminder
from app.models.petty_cash import PettyCashAccount, PettyCashTransaction
from app.models.mileage_claim import MileageClaim
from app.models.pay_run import PayRun, PayRunLine
from app.models.payroll_rules import PayrollRuleSet
from app.models.payment import Payment
from app.models.purchase_order import PurchaseOrder, PurchaseOrderLine
from app.models.push_subscription import PushSubscription
from app.models.quote import Quote, QuoteItem
from app.models.inventory import InventoryBomLine, InventoryItem, InventoryMovement, InventoryMovementType, InventoryPosting
from app.models.recurring import RecurringRule
from app.models.recurring_invoice import RecurringInvoice
from app.models.shared_state import BooksVersion, RateLimitEvent, UploadToken
from app.models.tax_rate import TaxRate
from app.models.time_billing import BillingRateOverride, Project, TimeEntry
from app.models.trial_balance import TrialBalance, TrialBalanceLine
from app.models.transaction import Transaction, TransactionAttachment, TransactionLine
from app.models.transaction_fee import PaymentMethod, TransactionFee, TransactionFeeApplication
from app.models.user import User
from app.models.user_problem import UserProblem
from app.models.user_activity import UserActivity

__all__ = [
    "Account",
    "AccountLevel",
    "AIChatMessage",
    "AIUsageEvent",
    "UserProblem",
    "UserActivity",
    "AIChatSession",
    "AIProposal",
    "AIReviewSample",
    "AuditLog",
    "BankStatement",
    "BankStatementRow",
    "Adjustment",
    "BudgetLimit",
    "Commitment",
    "CommitmentEvent",
    "PersonalHolding",
    "CreditNote",
    "EmployeePayProfile",
    "FixedAsset",
    "FixedAssetDepreciation",
    "Entity",
    "EquityEvent",
    "Shareholding",
    "ExchangeRate",
    "LearnedPreference",
    "MessengerLink",
    "MessengerOutbox",
    "MessengerSignIn",
    "MobileDevice",
    "MobileTurn",
    "MobileUpload",
    "MessengerUpdate",
    "SupportMessage",
    "SupportThread",
    "GoodsReceipt",
    "GoodsReceiptLine",
    "MigrationBatch",
    "MigrationPendingRecord",
    "Notification",
    "PettyCashAccount",
    "PettyCashTransaction",
    "Reminder",
    "MileageClaim",
    "PayRun",
    "PayRunLine",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "IntegrityCheck",
    "Invoice",
    "InvoiceItem",
    "Payment",
    "InventoryItem",
    "InventoryMovement",
    "InventoryPosting",
    "InventoryMovementType",
    "RecurringRule",
    "TaxRate",
    "BillingRateOverride",
    "Project",
    "TimeEntry",
    "TrialBalance",
    "TrialBalanceLine",
    "Transaction",
    "TransactionAttachment",
    "TransactionEntity",
    "TransactionFee",
    "TransactionFeeApplication",
    "TransactionLine",
    "TransactionVersion",
    "PaymentMethod",
    "ApiKey",
    "AppSetting",
    "DigestSetting",
    "PendingTimeEntry",
    "Company",
    "CompanyProfile",
    "User",
]

# Every journal line gets its base-currency amounts on flush (roadmap §4.6).
# Registered here so any code that can write a line has the hook.
import app.services.fx_base  # noqa: E402,F401
# its before_flush hook links a new entry on a party's own account to the party (scenario X4)
import app.services.party_accounts  # noqa: E402,F401
