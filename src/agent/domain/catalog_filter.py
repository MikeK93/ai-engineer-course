"""Catalog search filter. Public API: `CatalogFilter`, `NUMBER_FIELDS`, `TEXT_FIELDS`.

Bounds are optional. Exact fields stay optional too. Cap rates are stored ratios.
"""

from pydantic import BaseModel, ConfigDict


class CatalogFilter(BaseModel):
    """One search. `min_*` / `max_*` are bounds. Every other field is exact."""

    model_config = ConfigDict(extra="ignore")

    city: str | None = None
    address: str | None = None
    name: str | None = None
    deal_type: str | None = None
    property_type: str | None = None
    type_other: str | None = None
    condition: str | None = None
    region: str | None = None
    postal_code: str | None = None
    amenities: str | None = None
    seller: str | None = None
    as_of: str | None = None

    price: float | None = None
    noi: float | None = None
    cap_rate: float | None = None
    size: float | None = None
    total_price: float | None = None
    size_sqft: float | None = None

    min_price: float | None = None
    max_price: float | None = None
    min_noi: float | None = None
    max_noi: float | None = None
    min_cap_rate: float | None = None
    max_cap_rate: float | None = None
    min_size: float | None = None
    max_size: float | None = None
    min_total_price: float | None = None
    max_total_price: float | None = None
    min_size_sqft: float | None = None
    max_size_sqft: float | None = None


def _union_args(annotation: object) -> tuple:
    return tuple(getattr(annotation, "__args__", ()))


NUMBER_FIELDS = frozenset(
    name
    for name, field in CatalogFilter.model_fields.items()
    if float in _union_args(field.annotation)
)
TEXT_FIELDS = frozenset(CatalogFilter.model_fields) - NUMBER_FIELDS
