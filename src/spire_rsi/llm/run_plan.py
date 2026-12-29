"""Structured strategic plan for the hierarchical H arm.

The LLM strategic layer owns goals and constraints; it does not choose atomic
actions.  A ``RunPlan`` is deliberately small, executable and versioned so the
low-level policy grid can consume it and the episode log can show whether the
plan actually changed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

RUN_PLAN_SCHEMA_VERSION = "run-plan-v1"

RISK_LEVELS = frozenset({"low", "medium", "high"})
COMBAT_STANCES = frozenset({"aggressive", "balanced", "defensive", "burst"})
POTION_POLICIES = frozenset(
    {"always", "use_on_elite_or_boss", "save_for_boss", "never"}
)
RARE_CARD_POLICIES = frozenset({"always_take", "consider", "skip", "pivot"})
DECK_ROLES = frozenset(
    {
        "attack",
        "block",
        "scaling",
        "aoe",
        "draw",
        "energy",
        "exhaust",
        "debuff",
        "heal",
        "utility",
    }
)

TOP_LEVEL_FIELDS = frozenset(
    {"archetype", "deck", "route", "resources", "combat_stance", "review"}
)


class PlanValidationError(ValueError):
    """A plan update did not match the executable RunPlan contract."""


def _as_text(value: Any, *, field_name: str, max_length: int = 240) -> str:
    if not isinstance(value, str):
        raise PlanValidationError(f"{field_name} must be a string")
    text = value.strip()
    if not text:
        raise PlanValidationError(f"{field_name} must not be empty")
    if len(text) > max_length:
        raise PlanValidationError(f"{field_name} must be at most {max_length} characters")
    return text


def _as_text_tuple(value: Any, *, field_name: str) -> tuple[str, ...]:
    if isinstance(value, str):
        values = [part.strip() for part in value.split(",")]
    elif isinstance(value, (list, tuple)):
        values = list(value)
    else:
        raise PlanValidationError(f"{field_name} must be a list of strings")
    result = tuple(_as_text(item, field_name=field_name, max_length=80) for item in values)
    return result


def _as_confidence(value: Any, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlanValidationError(f"{field_name} must be a number")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise PlanValidationError(f"{field_name} must be in [0, 1]")
    return number


def _as_non_negative_int(value: Any, *, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PlanValidationError(f"{field_name} must be a non-negative integer")
    return value


def _normalise_word(value: Any, *, field_name: str) -> str:
    text = _as_text(value, field_name=field_name, max_length=80)
    return text.strip().lower().replace(" ", "_").replace("-", "_")


@dataclass(frozen=True)
class ArchetypePlan:
    primary: str = "balanced"
    confidence: float = 0.5
    pivot_condition: str = "pivot if the deck cannot answer the next elite or boss"

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> ArchetypePlan:
        allowed = {"primary", "confidence", "pivot_condition"}
        _reject_unknown(value, allowed, "archetype")
        return cls(
            primary=_normalise_word(
                value.get("primary", cls.primary), field_name="archetype.primary"
            ),
            confidence=_as_confidence(
                value.get("confidence", cls.confidence),
                field_name="archetype.confidence",
            ),
            pivot_condition=_as_text(
                value.get("pivot_condition", cls.pivot_condition),
                field_name="archetype.pivot_condition",
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DeckPlan:
    role_targets: tuple[str, ...] = ("attack", "block", "scaling")
    keep_roles: tuple[str, ...] = ()
    remove_roles: tuple[str, ...] = ()
    upgrade_order: tuple[str, ...] = ()
    rare_card_policy: str = "consider"

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> DeckPlan:
        allowed = {
            "role_targets",
            "keep_roles",
            "remove_roles",
            "upgrade_order",
            "rare_card_policy",
        }
        _reject_unknown(value, allowed, "deck")
        roles = {
            key: _validate_roles(
                value.get(key, getattr(cls, key)), field_name=f"deck.{key}"
            )
            for key in ("role_targets", "keep_roles", "remove_roles", "upgrade_order")
        }
        rare = _normalise_word(
            value.get("rare_card_policy", cls.rare_card_policy),
            field_name="deck.rare_card_policy",
        )
        if rare not in RARE_CARD_POLICIES:
            raise PlanValidationError(
                f"deck.rare_card_policy must be one of {sorted(RARE_CARD_POLICIES)}"
            )
        return cls(rare_card_policy=rare, **roles)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for key in ("role_targets", "keep_roles", "remove_roles", "upgrade_order"):
            data[key] = list(data[key])
        return data


@dataclass(frozen=True)
class RoutePlan:
    act_goal: str = "build a deck that can beat the act boss"
    risk_level: str = "medium"
    preferred_nodes: tuple[str, ...] = ("rest", "shop", "elite")
    avoid_nodes: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> RoutePlan:
        allowed = {"act_goal", "risk_level", "preferred_nodes", "avoid_nodes"}
        _reject_unknown(value, allowed, "route")
        risk = _normalise_word(
            value.get("risk_level", cls.risk_level), field_name="route.risk_level"
        )
        if risk not in RISK_LEVELS:
            raise PlanValidationError(f"route.risk_level must be one of {sorted(RISK_LEVELS)}")
        return cls(
            act_goal=_as_text(
                value.get("act_goal", cls.act_goal), field_name="route.act_goal"
            ),
            risk_level=risk,
            preferred_nodes=_as_text_tuple(
                value.get("preferred_nodes", cls.preferred_nodes),
                field_name="route.preferred_nodes",
            ),
            avoid_nodes=_as_text_tuple(
                value.get("avoid_nodes", cls.avoid_nodes),
                field_name="route.avoid_nodes",
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["preferred_nodes"] = list(data["preferred_nodes"])
        data["avoid_nodes"] = list(data["avoid_nodes"])
        return data


@dataclass(frozen=True)
class ResourcePlan:
    hp_floor: float = 0.35
    gold_reserve: int = 50
    potion_policy: str = "use_on_elite_or_boss"

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> ResourcePlan:
        allowed = {"hp_floor", "gold_reserve", "potion_policy"}
        _reject_unknown(value, allowed, "resources")
        policy = _normalise_word(
            value.get("potion_policy", cls.potion_policy),
            field_name="resources.potion_policy",
        )
        if policy not in POTION_POLICIES:
            raise PlanValidationError(
                f"resources.potion_policy must be one of {sorted(POTION_POLICIES)}"
            )
        return cls(
            hp_floor=_as_confidence(
                value.get("hp_floor", cls.hp_floor), field_name="resources.hp_floor"
            ),
            gold_reserve=_as_non_negative_int(
                value.get("gold_reserve", cls.gold_reserve),
                field_name="resources.gold_reserve",
            ),
            potion_policy=policy,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CombatStancePlan:
    normal: str = "balanced"
    elite: str = "balanced"
    boss: str = "balanced"

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> CombatStancePlan:
        allowed = {"normal", "elite", "boss"}
        _reject_unknown(value, allowed, "combat_stance")
        result: dict[str, str] = {}
        for key in ("normal", "elite", "boss"):
            stance = _normalise_word(
                value.get(key, getattr(cls, key)), field_name=f"combat_stance.{key}"
            )
            if stance not in COMBAT_STANCES:
                raise PlanValidationError(
                    f"combat_stance.{key} must be one of {sorted(COMBAT_STANCES)}"
                )
            result[key] = stance
        return cls(**result)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReviewPlan:
    next_triggers: tuple[str, ...] = ()
    open_questions: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> ReviewPlan:
        allowed = {"next_triggers", "open_questions"}
        _reject_unknown(value, allowed, "review")
        return cls(
            next_triggers=_as_text_tuple(
                value.get("next_triggers", cls.next_triggers),
                field_name="review.next_triggers",
            ),
            open_questions=_as_text_tuple(
                value.get("open_questions", cls.open_questions),
                field_name="review.open_questions",
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["next_triggers"] = list(data["next_triggers"])
        data["open_questions"] = list(data["open_questions"])
        return data


@dataclass(frozen=True)
class RunPlan:
    revision: int = 0
    archetype: ArchetypePlan = field(default_factory=ArchetypePlan)
    deck: DeckPlan = field(default_factory=DeckPlan)
    route: RoutePlan = field(default_factory=RoutePlan)
    resources: ResourcePlan = field(default_factory=ResourcePlan)
    combat_stance: CombatStancePlan = field(default_factory=CombatStancePlan)
    review: ReviewPlan = field(default_factory=ReviewPlan)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> RunPlan:
        _reject_unknown(
            value, TOP_LEVEL_FIELDS | {"revision", "schema_version"}, "run_plan"
        )
        version = value.get("schema_version", RUN_PLAN_SCHEMA_VERSION)
        if version != RUN_PLAN_SCHEMA_VERSION:
            raise PlanValidationError(f"unsupported run plan schema_version: {version}")
        revision = value.get("revision", 0)
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            raise PlanValidationError("revision must be a non-negative integer")
        return cls(
            revision=revision,
            archetype=ArchetypePlan.from_mapping(
                _mapping(value.get("archetype"), "archetype")
            ),
            deck=DeckPlan.from_mapping(_mapping(value.get("deck"), "deck")),
            route=RoutePlan.from_mapping(_mapping(value.get("route"), "route")),
            resources=ResourcePlan.from_mapping(
                _mapping(value.get("resources"), "resources")
            ),
            combat_stance=CombatStancePlan.from_mapping(
                _mapping(value.get("combat_stance"), "combat_stance")
            ),
            review=ReviewPlan.from_mapping(_mapping(value.get("review"), "review")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": RUN_PLAN_SCHEMA_VERSION,
            "revision": self.revision,
            "archetype": self.archetype.to_dict(),
            "deck": self.deck.to_dict(),
            "route": self.route.to_dict(),
            "resources": self.resources.to_dict(),
            "combat_stance": self.combat_stance.to_dict(),
            "review": self.review.to_dict(),
        }


def default_run_plan() -> RunPlan:
    return RunPlan()


def merge_plan(
    current: RunPlan, update: Mapping[str, Any]
) -> tuple[RunPlan, tuple[str, ...]]:
    """Merge a partial strategic update into ``current``.

    The revision increases only when an executable field actually changes.  A
    no-op confirmation keeps the revision stable so the log distinguishes a
    real plan change from a call that merely confirmed the existing plan.
    """

    if not isinstance(update, Mapping):
        raise PlanValidationError("plan update must be an object")
    _reject_unknown(update, TOP_LEVEL_FIELDS, "plan update")
    sections: dict[str, Any] = {}
    changed_fields: list[str] = []
    current_dict = current.to_dict()

    for section in ("archetype", "deck", "route", "resources", "combat_stance", "review"):
        if section not in update:
            continue
        patch = _mapping(update[section], section)
        if not patch:
            continue
        current_section = current_dict[section]
        unknown = set(patch) - set(current_section)
        if unknown:
            raise PlanValidationError(
                f"unknown fields in {section}: {', '.join(sorted(unknown))}"
            )
        candidate = {**current_section, **patch}
        parser = {
            "archetype": ArchetypePlan,
            "deck": DeckPlan,
            "route": RoutePlan,
            "resources": ResourcePlan,
            "combat_stance": CombatStancePlan,
            "review": ReviewPlan,
        }[section]
        sections[section] = parser.from_mapping(candidate)
        for key in patch:
            if patch[key] != current_section.get(key):
                changed_fields.append(f"{section}.{key}")

    if not changed_fields:
        return current, ()

    new_plan = RunPlan(
        revision=current.revision + 1,
        archetype=sections.get("archetype", current.archetype),
        deck=sections.get("deck", current.deck),
        route=sections.get("route", current.route),
        resources=sections.get("resources", current.resources),
        combat_stance=sections.get("combat_stance", current.combat_stance),
        review=sections.get("review", current.review),
    )
    return new_plan, tuple(changed_fields)


def _mapping(value: Any, field_name: str) -> Mapping[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise PlanValidationError(f"{field_name} must be an object")
    return value


def _reject_unknown(
    value: Mapping[str, Any], allowed: set[str] | frozenset[str], field_name: str
) -> None:
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        raise PlanValidationError(
            f"unknown {field_name} fields: {', '.join(unknown)}"
        )


def _validate_roles(value: Any, *, field_name: str) -> tuple[str, ...]:
    roles = _as_text_tuple(value, field_name=field_name)
    normalised = tuple(role.strip().lower() for role in roles)
    unknown = sorted(set(normalised) - DECK_ROLES)
    if unknown:
        raise PlanValidationError(
            f"{field_name} contains unsupported roles: {', '.join(unknown)}"
        )
    return normalised
