"""Fixed, content-free error codes with plain-language messages for the UI."""
from enum import StrEnum


class Code(StrEnum):
    INVALID_REQUEST = "INVALID_REQUEST"
    KEY_MISSING = "KEY_MISSING"
    KEY_REJECTED = "KEY_REJECTED"
    MODEL_UNSUPPORTED = "MODEL_UNSUPPORTED"
    BUDGET_REQUEST = "BUDGET_REQUEST"
    BUDGET_DAILY = "BUDGET_DAILY"
    BUDGET_MONTHLY = "BUDGET_MONTHLY"
    BUDGET_TOTAL = "BUDGET_TOTAL"
    BUSY = "BUSY"
    IMPORT_INVALID = "IMPORT_INVALID"
    RATE_LIMITED = "RATE_LIMITED"
    PROVIDER_PAUSED = "PROVIDER_PAUSED"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    PROVIDER_BUSY = "PROVIDER_BUSY"
    TIMEOUT = "TIMEOUT"
    NETWORK = "NETWORK"
    RESPONSE_INVALID = "RESPONSE_INVALID"
    RESPONSE_BLOCKED = "RESPONSE_BLOCKED"
    ACCOUNTING = "ACCOUNTING"
    TOO_LARGE = "TOO_LARGE"
    CANCELLED = "CANCELLED"
    STORAGE = "STORAGE"
    INTERNAL = "INTERNAL"


MESSAGES = {
    Code.INVALID_REQUEST: "The request couldn't be sent. Check the prompt and attached documents.",
    Code.KEY_MISSING: "Add an API key for this provider in Settings first.",
    Code.KEY_REJECTED: "The provider rejected this API key. Check it in Settings.",
    Code.MODEL_UNSUPPORTED: "This model isn't supported by SiriusX Prism yet.",
    Code.BUDGET_REQUEST: "This request could cost more than your per-request limit. Raise the limit in Settings or shorten the request.",
    Code.BUDGET_DAILY: "This request would go over today's spending limit. Raise it in Settings or try again tomorrow.",
    Code.BUDGET_MONTHLY: "This request would go over this month's spending limit. Raise it in Settings.",
    Code.BUDGET_TOTAL: "This request would go over your total spending limit. Raise or remove it in Settings.",
    Code.BUSY: "Prism is still working on your previous request. Wait for it to finish or press Stop.",
    Code.IMPORT_INVALID: "That file isn't a SiriusX Prism beta spending ledger, so nothing was imported.",
    Code.RATE_LIMITED: "You're sending requests very quickly. Wait a few seconds and try again.",
    Code.PROVIDER_PAUSED: "This provider failed several times in a row, so Prism paused it for a few minutes to protect your budget.",
    Code.PROVIDER_ERROR: "The provider returned an error. Nothing was retried automatically.",
    Code.PROVIDER_BUSY: "The provider is busy or rate-limiting this key. Try again shortly.",
    Code.TIMEOUT: "The provider took too long to answer. Nothing was retried automatically.",
    Code.NETWORK: "Couldn't reach the provider. Check your internet connection.",
    Code.RESPONSE_INVALID: "The provider sent a reply Prism couldn't verify, so it wasn't shown.",
    Code.RESPONSE_BLOCKED: "The provider blocked or cut off this answer.",
    Code.ACCOUNTING: "The provider's token count didn't match Prism's. Optimization for this model is now off until you turn it back on in Settings.",
    Code.TOO_LARGE: "The request is larger than Prism allows. Shorten the prompt or remove documents.",
    Code.CANCELLED: "Request stopped.",
    Code.STORAGE: "Prism couldn't write to its data folder.",
    Code.INTERNAL: "Something went wrong inside Prism. No details were recorded.",
}


class PrismError(Exception):
    """Carries only a fixed code and optional HTTP status — never content."""

    def __init__(self, code: Code, *, status: int | None = None):
        super().__init__(code.value)
        self.code = code
        self.status = status

    @property
    def message(self) -> str:
        return MESSAGES[self.code]

    def to_dict(self):
        return {"code": self.code.value, "message": self.message, "status": self.status}
