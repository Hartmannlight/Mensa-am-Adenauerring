"""Typed, immutable domain objects returned by the Mensa KA API."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Self
from uuid import UUID


class OpenStrEnum(StrEnum):
    """A string enum that preserves values added by a newer API schema."""

    @classmethod
    def _missing_(cls, value: object) -> Self:
        if not isinstance(value, str):
            raise ValueError(value)
        member = str.__new__(cls, value)
        member._name_ = f"UNKNOWN_{value}"
        member._value_ = value
        return member


class FoodType(OpenStrEnum):
    VEGAN = "VEGAN"
    VEGETARIAN = "VEGETARIAN"
    BEEF = "BEEF"
    BEEF_AW = "BEEF_AW"
    PORK = "PORK"
    PORK_AW = "PORK_AW"
    POULTRY = "POULTRY"
    FISH = "FISH"
    UNKNOWN = "UNKNOWN"


class Allergen(OpenStrEnum):
    CA = "CA"
    DI = "DI"
    EI = "EI"
    ER = "ER"
    FI = "FI"
    GE = "GE"
    HF = "HF"
    HA = "HA"
    KA = "KA"
    KR = "KR"
    LU = "LU"
    MA = "MA"
    ML = "ML"
    PA = "PA"
    PE = "PE"
    PI = "PI"
    QU = "QU"
    RO = "RO"
    SA = "SA"
    SE = "SE"
    SF = "SF"
    SN = "SN"
    SO = "SO"
    WA = "WA"
    WE = "WE"
    WT = "WT"
    LA = "LA"
    GL = "GL"


class Additive(OpenStrEnum):
    COLORANT = "COLORANT"
    PRESERVING_AGENTS = "PRESERVING_AGENTS"
    ANTIOXIDANT_AGENTS = "ANTIOXIDANT_AGENTS"
    FLAVOUR_ENHANCER = "FLAVOUR_ENHANCER"
    PHOSPHATE = "PHOSPHATE"
    SURFACE_WAXED = "SURFACE_WAXED"
    SULPHUR = "SULPHUR"
    ARTIFICIALLY_BLACKENED_OLIVES = "ARTIFICIALLY_BLACKENED_OLIVES"
    SWEETENER = "SWEETENER"
    LAXATIVE_IF_OVERUSED = "LAXATIVE_IF_OVERUSED"
    PHENYLALANINE = "PHENYLALANINE"
    ALCOHOL = "ALCOHOL"
    PRESSED_MEAT = "PRESSED_MEAT"
    GLAZING_WITH_CACAO = "GLAZING_WITH_CACAO"
    PRESSED_FISH = "PRESSED_FISH"


@dataclass(frozen=True, slots=True)
class Price:
    """Prices in euro cents."""

    student: int
    employee: int
    guest: int
    pupil: int

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Price:
        return cls(**value)

    def cents_for(self, group: str = "student") -> int:
        if group not in {"student", "employee", "guest", "pupil"}:
            raise ValueError(f"Unknown price group: {group}")
        return int(getattr(self, group))

    def euros_for(self, group: str = "student") -> Decimal:
        return Decimal(self.cents_for(group)) / Decimal(100)


@dataclass(frozen=True, slots=True)
class Ratings:
    average_rating: float
    ratings_count: int
    personal_rating: int | None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Ratings:
        return cls(
            average_rating=value["averageRating"],
            ratings_count=value["ratingsCount"],
            personal_rating=value.get("personalRating"),
        )


@dataclass(frozen=True, slots=True)
class MealStatistics:
    last_served: date | None
    next_served: date | None
    frequency: int
    is_new: bool

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> MealStatistics:
        return cls(
            last_served=_optional_date(value.get("lastServed")),
            next_served=_optional_date(value.get("nextServed")),
            frequency=value["frequency"],
            is_new=value["new"],
        )


@dataclass(frozen=True, slots=True)
class EnvironmentInfo:
    average_rating: int
    co2_rating: int
    co2_value_grams: int
    water_rating: int
    water_value_millilitres: int
    animal_welfare_rating: int
    rainforest_rating: int
    max_rating: int

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> EnvironmentInfo | None:
        if value is None:
            return None
        return cls(
            average_rating=value["averageRating"],
            co2_rating=value["co2Rating"],
            co2_value_grams=value["co2Value"],
            water_rating=value["waterRating"],
            water_value_millilitres=value["waterValue"],
            animal_welfare_rating=value["animalWelfareRating"],
            rainforest_rating=value["rainforestRating"],
            max_rating=value["maxRating"],
        )


@dataclass(frozen=True, slots=True)
class NutritionData:
    energy_kcal: int
    protein_grams: int
    carbohydrates_grams: int
    sugar_grams: int
    fat_grams: int
    saturated_fat_grams: int
    salt_grams: int

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> NutritionData | None:
        if value is None:
            return None
        return cls(
            energy_kcal=value["energy"],
            protein_grams=value["protein"],
            carbohydrates_grams=value["carbohydrates"],
            sugar_grams=value["sugar"],
            fat_grams=value["fat"],
            saturated_fat_grams=value["saturatedFat"],
            salt_grams=value["salt"],
        )


@dataclass(frozen=True, slots=True)
class Image:
    id: UUID
    url: str
    rank: float
    upvotes: int
    downvotes: int
    personal_upvote: bool
    personal_downvote: bool

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Image:
        return cls(
            id=UUID(value["id"]),
            url=value["url"],
            rank=value["rank"],
            upvotes=value["upvotes"],
            downvotes=value["downvotes"],
            personal_upvote=value.get("personalUpvote", False),
            personal_downvote=value.get("personalDownvote", False),
        )


@dataclass(frozen=True, slots=True)
class Side:
    id: UUID
    name: str
    meal_type: FoodType
    price: Price
    allergens: tuple[Allergen, ...]
    additives: tuple[Additive, ...]
    environment_info: EnvironmentInfo | None
    nutrition_data: NutritionData | None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Side:
        return cls(
            id=UUID(value["id"]),
            name=value["name"],
            meal_type=FoodType(value["mealType"]),
            price=Price.from_dict(value["price"]),
            allergens=tuple(Allergen(item) for item in value.get("allergens", [])),
            additives=tuple(Additive(item) for item in value.get("additives", [])),
            environment_info=EnvironmentInfo.from_dict(value.get("environmentInfo")),
            nutrition_data=NutritionData.from_dict(value.get("nutritionData")),
        )


@dataclass(frozen=True, slots=True)
class CanteenRef:
    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class LineRef:
    id: UUID
    name: str
    canteen: CanteenRef

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> LineRef:
        canteen = value["canteen"]
        return cls(
            id=UUID(value["id"]),
            name=value["name"],
            canteen=CanteenRef(id=UUID(canteen["id"]), name=canteen["name"]),
        )


@dataclass(frozen=True, slots=True)
class Meal:
    id: UUID
    name: str
    meal_type: FoodType
    ratings: Ratings
    price: Price
    statistics: MealStatistics
    allergens: tuple[Allergen, ...]
    additives: tuple[Additive, ...]
    images: tuple[Image, ...]
    sides: tuple[Side, ...]
    line: LineRef
    environment_info: EnvironmentInfo | None
    nutrition_data: NutritionData | None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Meal:
        return cls(
            id=UUID(value["id"]),
            name=value["name"],
            meal_type=FoodType(value["mealType"]),
            ratings=Ratings.from_dict(value["ratings"]),
            price=Price.from_dict(value["price"]),
            statistics=MealStatistics.from_dict(value["statistics"]),
            allergens=tuple(Allergen(item) for item in value.get("allergens", [])),
            additives=tuple(Additive(item) for item in value.get("additives", [])),
            images=tuple(Image.from_dict(item) for item in value.get("images", [])),
            sides=tuple(Side.from_dict(item) for item in value.get("sides", [])),
            line=LineRef.from_dict(value["line"]),
            environment_info=EnvironmentInfo.from_dict(value.get("environmentInfo")),
            nutrition_data=NutritionData.from_dict(value.get("nutritionData")),
        )

    def has_allergen(self, *allergens: Allergen | str, include_sides: bool = True) -> bool:
        wanted = {str(item) for item in allergens}
        if wanted.intersection(map(str, self.allergens)):
            return True
        return include_sides and any(
            wanted.intersection(map(str, side.allergens)) for side in self.sides
        )

    @property
    def food_types(self) -> frozenset[FoodType]:
        return frozenset((self.meal_type, *(side.meal_type for side in self.sides)))


@dataclass(frozen=True, slots=True)
class Line:
    id: UUID
    name: str
    meals: tuple[Meal, ...]

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Line:
        return cls(
            id=UUID(value["id"]),
            name=value["name"],
            meals=tuple(Meal.from_dict(item) for item in (value.get("meals") or [])),
        )


@dataclass(frozen=True, slots=True)
class Canteen:
    id: UUID
    name: str
    lines: tuple[Line, ...]

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Canteen:
        return cls(
            id=UUID(value["id"]),
            name=value["name"],
            lines=tuple(Line.from_dict(item) for item in value.get("lines", [])),
        )

    def find_line(self, line_id: UUID) -> Line | None:
        return next((line for line in self.lines if line.id == line_id), None)


@dataclass(frozen=True, slots=True)
class AuthInfo:
    client_id: UUID | None
    authenticated: bool
    api_ident: str
    request_hash: str
    auth_error: str | None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> AuthInfo:
        return cls(
            client_id=UUID(value["clientId"]) if value.get("clientId") else None,
            authenticated=value["authenticated"],
            api_ident=value["apiIdent"],
            request_hash=value["hash"],
            auth_error=value.get("authError"),
        )


@dataclass(frozen=True, slots=True)
class DailySnapshot:
    service_date: date
    fetched_at: datetime
    api_version: str
    auth: AuthInfo
    canteens: tuple[Canteen, ...]
    raw_payload: str

    @classmethod
    def from_api_data(
        cls,
        *,
        service_date: date,
        fetched_at: datetime,
        data: dict[str, Any],
        raw_payload: str,
    ) -> DailySnapshot:
        return cls(
            service_date=service_date,
            fetched_at=fetched_at,
            api_version=data["apiVersion"],
            auth=AuthInfo.from_dict(data["getMyAuth"]),
            canteens=tuple(Canteen.from_dict(item) for item in data["getCanteens"]),
            raw_payload=raw_payload,
        )

    @property
    def lines(self) -> tuple[Line, ...]:
        return tuple(line for canteen in self.canteens for line in canteen.lines)

    @property
    def meals(self) -> tuple[Meal, ...]:
        return tuple(meal for line in self.lines for meal in line.meals)

    @property
    def content_hash(self) -> str:
        data = dict(json.loads(self.raw_payload).get("data", {}))
        data.pop("getMyAuth", None)
        canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def find_canteen(self, canteen_id: UUID) -> Canteen | None:
        return next((canteen for canteen in self.canteens if canteen.id == canteen_id), None)


def _optional_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None
