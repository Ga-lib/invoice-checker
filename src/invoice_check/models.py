"""Documents and results. Money is whole paisa; VAT rates are basis points (15% = 1500).

A field is None when it could not be read. The rules send those documents to review.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, PlainSerializer


def _exact(value):
    """Decimal without needless zeros: 2.50 is 2.5 and 10 is 10."""
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        return value
    value = Decimal(str(value)).normalize()
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value


def _number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


# Up to three decimals, like 2.5 kg. Decimal, because 0.1 + 0.2 must be 0.3.
Quantity = Annotated[
    Decimal, BeforeValidator(_exact), PlainSerializer(_number, return_type=int | float)
]


class Model(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


class OrderLine(Model):
    code: str | None
    description: str | None
    quantity: Quantity | None
    unit_price: int | None


class PurchaseOrder(Model):
    number: str | None
    supplier: str | None
    currency: str | None
    vat_rate: int | None
    lines: tuple[OrderLine, ...]
    freight: int | None = None  # may be missing, most papers have no delivery charge


class DeliveryLine(Model):
    code: str | None
    description: str | None
    quantity: Quantity | None


class DeliveryNote(Model):
    number: str | None
    po_number: str | None
    supplier: str | None
    lines: tuple[DeliveryLine, ...]


class InvoiceLine(Model):
    code: str | None
    description: str | None
    quantity: Quantity | None
    unit_price: int | None
    line_total: int | None


class Invoice(Model):
    number: str | None
    date: str | None
    po_number: str | None
    delivery_number: str | None
    supplier: str | None
    currency: str | None
    vat_rate: int | None
    lines: tuple[InvoiceLine, ...]
    subtotal: int | None
    freight: int | None = None
    vat: int | None
    total: int | None


class IssueCode(StrEnum):
    UNREADABLE = "unreadable"
    WRONG_DOCUMENT = "wrong_document"
    PRICE_MISMATCH = "price_mismatch"
    VAT_RATE_MISMATCH = "vat_rate_mismatch"
    OVER_DELIVERED = "over_delivered"
    OVER_ORDERED = "over_ordered"
    NOT_ORDERED = "not_ordered"
    WRONG_TOTAL = "wrong_total"
    FREIGHT = "freight"
    DUPLICATE = "duplicate"
    FROM_PICTURE = "from_picture"


class Issue(Model):
    code: IssueCode
    message: str


class Result(Model):
    issues: tuple[Issue, ...]

    @property
    def passed(self) -> bool:
        return not self.issues

    @property
    def codes(self) -> set[IssueCode]:
        return {issue.code for issue in self.issues}
