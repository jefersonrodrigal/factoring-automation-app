"""Borderôs, seus itens e aprovações."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from factoring_automation.domain.enums import ApprovalDecision, BorderoStatus
from factoring_automation.infrastructure.persistence.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)
from factoring_automation.infrastructure.persistence.types import (
    Money,
    UtcDateTime,
    str_enum,
)

if TYPE_CHECKING:
    from factoring_automation.infrastructure.persistence.models.party import (
        Company,
        FactoringCompany,
    )
    from factoring_automation.infrastructure.persistence.models.receivable import Receivable
    from factoring_automation.infrastructure.persistence.models.user import User


class Bordero(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Lote de recebíveis oferecido a uma empresa de factoring."""

    __tablename__ = "borderos"
    __table_args__ = (UniqueConstraint("factoring_company_id", "number"),)

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), index=True
    )
    factoring_company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("factoring_companies.id", ondelete="RESTRICT"), index=True
    )
    number: Mapped[str] = mapped_column(String(32))
    status: Mapped[BorderoStatus] = mapped_column(
        str_enum(BorderoStatus, "bordero_status"), default=BorderoStatus.DRAFT, index=True
    )
    operation_date: Mapped[date | None] = mapped_column(Date)
    submitted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    notes: Mapped[str | None] = mapped_column(Text)

    company: Mapped[Company] = relationship()
    factoring_company: Mapped[FactoringCompany] = relationship()
    items: Mapped[list[BorderoItem]] = relationship(
        back_populates="bordero", cascade="all, delete-orphan", passive_deletes=True
    )
    approvals: Mapped[list[Approval]] = relationship(
        back_populates="bordero", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def total_amount(self) -> Decimal:
        """Soma dos valores dos itens ativos."""
        return sum((item.amount for item in self.items if item.is_active), Decimal("0.00"))


class BorderoItem(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """Recebível incluído em um borderô.

    Integridade garantida pelo banco:

    - ``uq_bordero_items_bordero_id_receivable_id``: o mesmo recebível não entra
      duas vezes no mesmo borderô;
    - ``uq_bordero_items_active_receivable`` (índice único parcial): um recebível só
      pode estar em **um** borderô ativo por vez. Itens de borderôs rejeitados ou
      cancelados são marcados ``is_active = false`` e liberam o recebível.
    """

    __tablename__ = "bordero_items"
    __table_args__ = (
        UniqueConstraint("bordero_id", "receivable_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index(
            "uq_bordero_items_active_receivable",
            "receivable_id",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active"),
        ),
    )

    bordero_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("borderos.id", ondelete="CASCADE"), index=True
    )
    receivable_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("receivables.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Money)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    bordero: Mapped[Bordero] = relationship(back_populates="items")
    receivable: Mapped[Receivable] = relationship()


class Approval(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Decisão de um usuário aprovador sobre um borderô."""

    __tablename__ = "approvals"
    __table_args__ = (
        UniqueConstraint("bordero_id", "user_id"),
        CheckConstraint(
            "(decision = 'pending' AND decided_at IS NULL)"
            " OR (decision <> 'pending' AND decided_at IS NOT NULL)",
            name="decided_at_matches_decision",
        ),
    )

    bordero_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("borderos.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    decision: Mapped[ApprovalDecision] = mapped_column(
        str_enum(ApprovalDecision, "approval_decision"), default=ApprovalDecision.PENDING
    )
    comment: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    bordero: Mapped[Bordero] = relationship(back_populates="approvals")
    user: Mapped[User] = relationship()
