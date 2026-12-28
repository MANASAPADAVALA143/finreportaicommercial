"""What may leave for the AI provider. Applied to every tool result and request, whatever the tool returned.

Contact details, bank account numbers, tax numbers and staff identities are not needed for any agent's task.
Names, invoice numbers, dates, amounts and bank descriptions are, and are sent.
"""
from __future__ import annotations

import re
from typing import Any

_DROP = re.compile(r"(^|_)(e?mail|phone|mobile|whatsapp|iban|swift|bic|account_number|account_no|trn|vat_number|tax_id|gstin|pan|passport|"
                   r"emirates_id|address|contact|created_by|posted_by|approved_by|updated_by|user_id|password|token|secret|api_key)$", re.I)
_KEEP_KEYS = {"has_email"}
_IDENTIFIER = re.compile(r"(^|_)(ref|id|code|number|reference)$", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,3})?\b")
_PHONE = re.compile(r"(?<![\w.,])\+\d[\d\s()-]{7,17}\d\b")
_LONG_NUMBER = re.compile(r"(?<![\w.,-])(?:\d[ -]?){9,18}\d(?![\w-]|[.,]\d)")


def _identifiers(value: Any, out: set[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if _IDENTIFIER.search(str(k)) and isinstance(v, (str, int)) and not _DROP.search(str(k)):
                out.add(str(v))
            else:
                _identifiers(v, out)
    elif isinstance(value, list):
        for v in value:
            _identifiers(v, out)


def clean_text(text: str, keep: frozenset[str] | set[str] = frozenset()) -> str:
    text = _EMAIL.sub("[email removed]", text)
    text = _IBAN.sub(lambda m: m.group() if m.group() in keep else "[account removed]", text)
    text = _PHONE.sub("[phone removed]", text)
    # Dates written 2026-12-28 have 8 digits, below the 10-digit limit.
    return _LONG_NUMBER.sub(lambda m: m.group() if m.group() in keep else "[number removed]", text)


def minimise(result: dict[str, Any]) -> dict[str, Any]:
    keep: set[str] = set()
    _identifiers(result, keep)

    def walk(value: Any, key: str = "") -> Any:
        if isinstance(value, dict):
            return {k: walk(v, str(k)) for k, v in value.items() if str(k) in _KEEP_KEYS or not _DROP.search(str(k))}
        if isinstance(value, list):
            return [walk(v, key) for v in value]
        if isinstance(value, str):
            return _EMAIL.sub("[email removed]", value) if _IDENTIFIER.search(key) else clean_text(value, keep)
        return value

    return walk(result)
