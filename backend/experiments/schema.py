"""Untrusted language proposals and conversation-local validated state."""
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Budget(StrictModel):
    minimum: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    maximum: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(default=None, pattern=r'^[A-Z]{3}$')
    minimum_inclusive: bool = False
    maximum_inclusive: bool = False

    @model_validator(mode='after')
    def ordered(self):
        if self.minimum is not None and self.maximum is not None:
            if self.minimum > self.maximum or self.minimum == self.maximum and not (self.minimum_inclusive and self.maximum_inclusive):
                raise ValueError('Empty price interval')
        if (self.minimum is not None or self.maximum is not None) and not self.currency:
            raise ValueError('Currency required')
        return self


class BudgetUpdate(StrictModel):
    action: Literal['keep', 'set', 'replace', 'clear'] = 'keep'
    value: Budget | None = None


class Task(StrictModel):
    # This list limits executable business operations, not legitimate customer topics.
    # information routes all other questions through ordinary reference retrieval.
    kind: Literal['price', 'filter', 'cheapest', 'most_expensive', 'compare', 'stock', 'shipping', 'information', 'capability']
    entity_ids: list[str] = Field(default_factory=list, max_length=20)
    query: str = Field(default='', max_length=2000)
    relation: Literal['cheaper', 'more_expensive', 'equal'] | None = None
    order_total: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(default=None, pattern=r'^[A-Z]{3}$')


class Proposal(StrictModel):
    intent: Literal['new', 'confirm', 'resolve'] = 'new'
    tasks: list[Task] = Field(default_factory=list, max_length=6)
    budget: BudgetUpdate = Field(default_factory=BudgetUpdate)
    categories_action: Literal['keep', 'set', 'replace', 'clear'] = 'keep'
    categories: list[str] = Field(default_factory=list, max_length=20)
    scope: Literal['keep', 'whole', 'restricted'] = 'keep'
    scope_ids: list[str] = Field(default_factory=list, max_length=20)
    subject_id: str | None = None
    target_id: str | None = None
    candidate_ids: list[str] = Field(default_factory=list, max_length=20)
    needs_clarification: bool = False


class Memory(StrictModel):
    budget: Budget = Field(default_factory=Budget)
    categories: list[str] = Field(default_factory=list)
    scope_ids: list[str] = Field(default_factory=list)
    subject_id: str | None = None
    target_id: str | None = None
    last: Proposal | None = None
    pending: Proposal | None = None


class AnswerPart(StrictModel):
    task_index: int = Field(ge=0, le=5)
    text: str = Field(min_length=1, max_length=2400)


class Draft(StrictModel):
    parts: list[AnswerPart] = Field(min_length=1, max_length=6)
