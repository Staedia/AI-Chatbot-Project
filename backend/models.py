"""Dependency-neutral schemas shared by storage and pipeline stages."""
from __future__ import annotations
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator
from backend.matching import money_values

class ProductData(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    category: str = Field(default='', max_length=80)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=30)
    availability: Literal['unknown', 'in_stock', 'out_of_stock'] = 'unknown'


class PolicyData(BaseModel):
    model_config = ConfigDict(extra='forbid')
    window_days: int | None = Field(default=None, ge=0, le=36500)
    conditions: list[str] = Field(default_factory=list, max_length=20)
    applies_to: Literal['standard', 'damaged', 'all'] = 'standard'


class Entry(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(pattern=r'^[a-z0-9][a-z0-9-]{0,63}$')
    topic: str = Field(pattern=r'^[a-z0-9][a-z0-9.-]{0,79}$')
    category: Literal['store', 'product', 'shipping', 'returns', 'faq', 'guidelines']
    title: str = Field(min_length=1, max_length=120)
    keywords: list[str] = Field(min_length=1, max_length=20)
    content: str = Field(min_length=1, max_length=1800)
    scope: str = Field(default='', max_length=80)
    product: ProductData | None = None
    policy: PolicyData | None = None
    facts: dict[str, StrictStr | StrictInt | StrictBool] = Field(default_factory=dict, max_length=30)

    @model_validator(mode='after')
    def metadata_limits(self):
        values = [*self.keywords, *self.facts.keys(), *[str(v) for v in self.facts.values()]]
        if self.product:
            if self.category != 'product':
                raise ValueError('Product metadata requires product category')
            values += self.product.aliases + self.product.tags
            # A product record must not carry a stale prose price alongside its structured price.
            prices = money_values(self.content, self.product.currency)
            expected = (self.product.price, self.product.currency)
            if self.product.price is not None and prices and prices != {expected}:
                raise ValueError('Product content contradicts its structured price/currency')
        if self.policy:
            values += self.policy.conditions
        if any(not v.strip() or len(v) > 200 for v in values):
            raise ValueError('Metadata values must contain 1–200 characters')
        if any(len(v) > 80 for v in self.keywords):
            raise ValueError('Keywords must contain 1–80 characters')
        return self

    @classmethod
    def checked(cls, value):
        entry = cls.model_validate(value)
        if any(not word.strip() or len(word) > 80 for word in entry.keywords):
            raise ValueError('Keywords must contain 1–80 characters')
        return entry


Operation = Literal['lookup', 'recommendation', 'budget_filter', 'comparison', 'alternatives', 'availability', 'policy', 'cheapest', 'most_expensive', 'clarification']


class FilterUpdate(BaseModel):
    mode: Literal['keep', 'set', 'clear'] = 'keep'
    values: dict = Field(default_factory=dict)


class CategoryUpdate(BaseModel):
    mode: Literal['keep', 'set', 'clear'] = 'keep'
    values: list[str] = Field(default_factory=list)


class SearchScope(BaseModel):
    mode: Literal['context', 'subset', 'catalogue'] = 'context'
    product_ids: list[str] = Field(default_factory=list)


class ConversationState(BaseModel):
    model_config = ConfigDict(extra='forbid')
    subject_id: str | None = None
    comparison_target_id: str | None = None
    candidate_ids: list[str] = Field(default_factory=list)
    active_filters: dict = Field(default_factory=dict)
    active_categories: list[str] = Field(default_factory=list)
    service_topic: str | None = None
    pending_operation: Literal['comparison', 'alternatives'] | None = None
    pending_slot: Literal['subject', 'target'] | None = None
    pending_relation: Literal['cheaper', 'more_expensive', 'equal'] | None = None
    # Candidate-only context. Excluded from ordinary evidence serialization.
    last_task: InterpretedRequest | None = Field(default=None, exclude=True)
    pending_task: InterpretedRequest | None = Field(default=None, exclude=True)
    task_question: str = Field(default='', max_length=2000, exclude=True)
    pending_question: str = Field(default='', max_length=2000, exclude=True)
    displayed_ids: list[str] = Field(default_factory=list, max_length=20, exclude=True)


class InterpretedRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    operation: Operation = 'lookup'
    operations: list[Operation] = Field(default_factory=list, max_length=2)
    budget_update: FilterUpdate = Field(default_factory=FilterUpdate)
    category_update: CategoryUpdate = Field(default_factory=CategoryUpdate)
    scope: SearchScope = Field(default_factory=SearchScope)
    subject_id: str | None = None
    target_id: str | None = None
    candidate_ids: list[str] = Field(default_factory=list)
    constraints: dict = Field(default_factory=dict)
    product_categories: list[str] = Field(default_factory=list)
    service_topics: list[str] = Field(default_factory=list)
    requested_relation: Literal['cheaper', 'more_expensive', 'equal'] | None = None
    damaged_claim: bool = False
    policy_issue: Literal['general', 'delivery_guarantee', 'damaged'] = 'general'
    reason: str = 'matched'
    state: ConversationState = Field(default_factory=ConversationState)
    effective_question: str | None = Field(default=None, max_length=2000, exclude=True)
    unresolved_operation: Operation | None = Field(default=None, exclude=True)
    retain_task: bool = Field(default=False, exclude=True)
    abandon_task: bool = Field(default=False, exclude=True)


class VerifiedProduct(BaseModel):
    id: str
    title: str
    price: Decimal | None = None
    currency: str | None = None
    availability: Literal['unknown', 'in_stock', 'out_of_stock'] = 'unknown'
    aliases: list[str] = Field(default_factory=list)


class PriceComparison(BaseModel):
    subject_id: str
    target_id: str
    relation: Literal['cheaper', 'more_expensive', 'equal', 'unknown'] = 'unknown'
    difference: Decimal | None = None
    currency: str | None = None
    unknown_reason: str | None = None


EvidenceStatus = Literal['known_positive', 'known_negative', 'conditional', 'unknown', 'conflicting']


class EvidenceFact(BaseModel):
    entity_id: str
    attribute: str
    value: str | int | bool | Decimal | None = None
    currency: str | None = None
    unit: str | None = None
    scope: str = ''
    conditions: list[str] = Field(default_factory=list)
    status: EvidenceStatus = 'unknown'
    source_ids: list[str] = Field(default_factory=list)
    derived: bool = False


class Capabilities(BaseModel):
    """Actual application tools, not permissions inferred from customer or merchant text."""
    change_merchant_data: bool = False
    approve_refunds: bool = False
    contact_staff: bool = False
    submit_requests: bool = False
    access_orders: bool = False
    live_transfer: bool = False


class AnswerEvidence(BaseModel):
    status: Literal['known_positive', 'known_negative', 'conditional', 'unknown', 'conflicting'] = 'unknown'
    source_ids: list[str] = Field(default_factory=list)
    products: list[VerifiedProduct] = Field(default_factory=list)
    comparison: PriceComparison | None = None
    selected_ids: list[str] = Field(default_factory=list)
    applicable_policy_ids: list[str] = Field(default_factory=list)
    unknown_details: list[str] = Field(default_factory=list)
    facts: list[EvidenceFact] = Field(default_factory=list)
    extrema: dict[str, list[str]] = Field(default_factory=dict)
    capabilities: Capabilities = Field(default_factory=Capabilities)


class CatalogueResult(BaseModel):
    product_ids: list[str] = Field(default_factory=list)
    required_ids: list[str] = Field(default_factory=list)
    constraints: dict = Field(default_factory=dict)
    conflicts: list[str] = Field(default_factory=list)
    reason: str = 'matched'
    answer: AnswerEvidence = Field(default_factory=AnswerEvidence)


class Retrieval(BaseModel):
    entries: list[Entry] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    reason: str = 'matched'
    focus_ids: list[str] = Field(default_factory=list)
    context_topic: str | None = None
    constraints: dict = Field(default_factory=dict)
    matched_count: int = 0
    truncated: bool = False
    excluded_names: list[str] = Field(default_factory=list, exclude=True)
    # Full-snapshot identities for validating unrelated named entities. Never sent to the model.
    catalogue_identities: list[VerifiedProduct] = Field(default_factory=list, exclude=True)
    request: InterpretedRequest | None = None
    answer: AnswerEvidence | None = None



CONFLICT = "The available information for that topic conflicts, so I can’t confirm an accurate answer. Please ask the business team to clarify it. I cannot perform a live transfer."


