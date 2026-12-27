"""Deterministic public-state rule tree for E-arm control flow (ADAPT-009).

Rules are data: they are stored in the harness artifact, evaluated against
features derived only from the public observation and legal action labels, and
used before a model call.  A matched rule selects a legal label that satisfies
its action selector, optionally choosing the highest public damage or block
value; ties keep host order.  An unmatched condition or selector falls through
to the next rule and finally to the language model.  A lethal selector filters
to attacks whose public damage covers the target's public HP and block.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

MAX_RULES = 64
MAX_CONDITION_DEPTH = 16
MAX_CONDITION_NODES = 256
MAX_SELECTOR_TERMS = 16
MAX_RULE_ID_CHARS = 80
MAX_TERM_CHARS = 80

FEATURE_TYPES: dict[str, str] = {
    "kind": "str",
    "hp": "number",
    "hp_max": "number",
    "block": "number",
    "energy": "number",
    "energy_max": "number",
    "hand_size": "number",
    "playable_cards": "number",
    "enemy_count": "number",
    "incoming_damage": "number",
    "incoming_hits": "number",
    "unblocked_damage": "number",
    "attack_actions": "number",
    "block_actions": "number",
    "potion_actions": "number",
    "action_count": "number",
    "end_turn_index": "number",
    "lethal_incoming": "bool",
    "has_lethal_attack": "bool",
    "can_full_block": "bool",
    "has_end_turn": "bool",
    "has_potion_action": "bool",
}
NUMERIC_OPS = frozenset({"eq", "ne", "lt", "le", "gt", "ge"})
BOOL_OPS = frozenset({"eq", "ne"})
STRING_OPS = frozenset({"eq", "ne", "contains"})
_DAMAGE_RE = re.compile(r"\bDeal (\d+) damage\b(?:\s+(\d+)\s+times)?", re.IGNORECASE)
_BLOCK_RE = re.compile(r"\bGain (\d+) Block\b", re.IGNORECASE)
_HITCOUNT_RE = re.compile(r"\{HitCount:choose\((\d+)\):[^}]*\}", re.IGNORECASE)
_TARGET_RE = re.compile(
    r"->\s+creature#\d+.*?\bHP (\d+)/(\d+)(?:\s+block (\d+))?",
    re.IGNORECASE,
)


def _damage_value(label: str) -> int:
    match = _DAMAGE_RE.search(label)
    if not match:
        return 0
    value = int(match.group(1))
    if match.group(2) is not None:
        value *= int(match.group(2))
    else:
        hitcount = _HITCOUNT_RE.match(label[match.end() :].lstrip())
        if hitcount:
            value *= int(hitcount.group(1))
    return value


def _is_lethal_attack(label: str) -> bool:
    if not label.startswith("PLAY_CARD ") or "[Attack]" not in label:
        return False
    damage = _damage_value(label)
    target = _TARGET_RE.search(label)
    if damage <= 0 or not target:
        return False
    hp = int(target.group(1))
    target_block = int(target.group(3) or 0)
    return damage >= hp + target_block


def _block_value(label: str) -> int:
    match = _BLOCK_RE.search(label)
    return int(match.group(1)) if match else 0


class HarnessRuleError(ValueError):
    """A rule tree is malformed or cannot be used for a public decision."""


@dataclass(frozen=True)
class Predicate:
    feature: str
    op: str
    value: Any

    def evaluate(self, features: dict[str, Any]) -> bool:
        actual = features.get(self.feature)
        if self.op == "eq":
            return actual == self.value
        if self.op == "ne":
            return actual != self.value
        if self.op == "contains":
            return isinstance(actual, str) and str(self.value) in actual
        if actual is None or isinstance(actual, bool) or isinstance(self.value, bool):
            return False
        if self.op == "lt":
            return actual < self.value
        if self.op == "le":
            return actual <= self.value
        if self.op == "gt":
            return actual > self.value
        if self.op == "ge":
            return actual >= self.value
        raise HarnessRuleError(f"unsupported predicate op: {self.op!r}")


@dataclass(frozen=True)
class AllOf:
    conditions: tuple[Condition, ...]

    def evaluate(self, features: dict[str, Any]) -> bool:
        return all(condition.evaluate(features) for condition in self.conditions)


@dataclass(frozen=True)
class AnyOf:
    conditions: tuple[Condition, ...]

    def evaluate(self, features: dict[str, Any]) -> bool:
        return any(condition.evaluate(features) for condition in self.conditions)


@dataclass(frozen=True)
class NotOf:
    condition: Condition

    def evaluate(self, features: dict[str, Any]) -> bool:
        return not self.condition.evaluate(features)


Condition = Predicate | AllOf | AnyOf | NotOf


@dataclass(frozen=True)
class ActionSelector:
    verb: str | None
    prefix: str | None
    contains: tuple[str, ...]
    max_damage: bool = False
    max_block: bool = False
    lethal: bool = False

    def first_match(self, labels: list[str]) -> int | None:
        matches: list[int] = []
        for index, label in enumerate(labels):
            if self.verb is not None and label.split(" ", 1)[0] != self.verb:
                continue
            if self.prefix is not None and not label.startswith(self.prefix):
                continue
            if any(term not in label for term in self.contains):
                continue
            if self.lethal and not _is_lethal_attack(label):
                continue
            matches.append(index)
        if not matches:
            return None
        if self.max_damage:
            scored = [(_damage_value(labels[index]), index) for index in matches]
        elif self.max_block:
            scored = [(_block_value(labels[index]), index) for index in matches]
        else:
            return matches[0]
        best_score = max(score for score, _ in scored)
        if best_score <= 0:
            return None
        return next(index for score, index in scored if score == best_score)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    condition: Condition
    selector: ActionSelector


@dataclass(frozen=True)
class RuleDecision:
    index: int
    rule_id: str


@dataclass(frozen=True)
class RuleSet:
    rules: tuple[Rule, ...] = ()

    def rule_ids(self) -> tuple[str, ...]:
        return tuple(rule.rule_id for rule in self.rules)

    def decide(
        self,
        observation: str,
        legal_actions: list[str],
        kind_name: str,
    ) -> RuleDecision | None:
        if not self.rules:
            return None
        if not legal_actions:
            raise HarnessRuleError("rule control received no legal actions")
        features = public_features(observation, legal_actions, kind_name)
        for rule in self.rules:
            if not rule.condition.evaluate(features):
                continue
            index = rule.selector.first_match(legal_actions)
            if index is not None:
                return RuleDecision(index=index, rule_id=rule.rule_id)
        return None


class _ParseState:
    def __init__(self) -> None:
        self.nodes = 0

    def count_node(self) -> None:
        self.nodes += 1
        if self.nodes > MAX_CONDITION_NODES:
            raise HarnessRuleError(
                f"rule condition has more than {MAX_CONDITION_NODES} nodes"
            )


def parse_rules(raw: Any) -> RuleSet:
    """Validate an artifact's rule array and compile immutable rule objects."""

    if raw is None:
        return RuleSet()
    if not isinstance(raw, list):
        raise HarnessRuleError("control_flow.rules must be a list")
    if len(raw) > MAX_RULES:
        raise HarnessRuleError(f"control_flow.rules has more than {MAX_RULES} rules")
    rules: list[Rule] = []
    seen: set[str] = set()
    for position, item in enumerate(raw):
        if not isinstance(item, dict):
            raise HarnessRuleError(f"rule[{position}] must be an object")
        unknown = sorted(set(item) - {"id", "when", "action"})
        if unknown:
            raise HarnessRuleError(f"rule[{position}] has unsupported keys: {unknown}")
        if "when" not in item or "action" not in item:
            raise HarnessRuleError(f"rule[{position}] needs when and action")
        rule_id = item.get("id")
        if not isinstance(rule_id, str) or not rule_id.strip():
            raise HarnessRuleError(f"rule[{position}].id must be a non-empty string")
        rule_id = rule_id.strip()
        if len(rule_id) > MAX_RULE_ID_CHARS:
            raise HarnessRuleError(
                f"rule[{position}].id exceeds {MAX_RULE_ID_CHARS} characters"
            )
        if rule_id in seen:
            raise HarnessRuleError(f"duplicate rule id: {rule_id!r}")
        seen.add(rule_id)
        condition = _parse_condition(item["when"], depth=0, state=_ParseState())
        selector = _parse_selector(item["action"], position)
        rules.append(Rule(rule_id=rule_id, condition=condition, selector=selector))
    return RuleSet(tuple(rules))


def _parse_condition(raw: Any, *, depth: int, state: _ParseState) -> Condition:
    if depth > MAX_CONDITION_DEPTH:
        raise HarnessRuleError(
            f"rule condition exceeds depth limit {MAX_CONDITION_DEPTH}"
        )
    if not isinstance(raw, dict) or not raw:
        raise HarnessRuleError("rule condition must be a non-empty object")
    state.count_node()

    logical = [key for key in ("all", "any", "not") if key in raw]
    if logical:
        if len(raw) != 1 or len(logical) != 1:
            raise HarnessRuleError(
                "logical condition must contain exactly one of all/any/not"
            )
        key = logical[0]
        value = raw[key]
        if key == "not":
            return NotOf(_parse_condition(value, depth=depth + 1, state=state))
        if not isinstance(value, list) or not value:
            raise HarnessRuleError(f"condition.{key} must be a non-empty list")
        children = tuple(
            _parse_condition(child, depth=depth + 1, state=state) for child in value
        )
        return AllOf(children) if key == "all" else AnyOf(children)

    unknown = sorted(set(raw) - {"feature", "op", "value"})
    if unknown:
        raise HarnessRuleError(f"predicate has unsupported keys: {unknown}")
    if set(raw) != {"feature", "op", "value"}:
        raise HarnessRuleError("predicate needs exactly feature, op and value")
    feature = raw["feature"]
    if not isinstance(feature, str) or feature not in FEATURE_TYPES:
        raise HarnessRuleError(f"unknown public feature: {feature!r}")
    op = raw["op"]
    if not isinstance(op, str) or op not in NUMERIC_OPS | BOOL_OPS | STRING_OPS:
        raise HarnessRuleError(f"unsupported predicate op: {op!r}")
    value = raw["value"]
    feature_type = FEATURE_TYPES[feature]
    if feature_type == "number":
        if op not in NUMERIC_OPS or isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HarnessRuleError(
                f"feature {feature!r} requires a numeric comparison and value"
            )
    elif feature_type == "bool":
        if op not in BOOL_OPS or not isinstance(value, bool):
            raise HarnessRuleError(
                f"feature {feature!r} requires eq/ne with a boolean value"
            )
    else:
        if op not in STRING_OPS or not isinstance(value, str):
            raise HarnessRuleError(
                f"feature {feature!r} requires a string comparison and value"
            )
    return Predicate(feature=feature, op=op, value=value)


def _parse_selector(raw: Any, position: int) -> ActionSelector:
    if not isinstance(raw, dict) or not raw:
        raise HarnessRuleError(f"rule[{position}].action must be a non-empty object")
    unknown = sorted(
        set(raw) - {"verb", "prefix", "contains", "max_damage", "max_block", "lethal"}
    )
    if unknown:
        raise HarnessRuleError(f"rule[{position}].action has unsupported keys: {unknown}")
    verb = raw.get("verb")
    prefix = raw.get("prefix")
    contains_raw = raw.get("contains", [])
    max_damage = raw.get("max_damage", False)
    max_block = raw.get("max_block", False)
    lethal = raw.get("lethal", False)
    if not isinstance(max_damage, bool) or not isinstance(max_block, bool):
        raise HarnessRuleError(
            f"rule[{position}].action max_damage/max_block must be boolean"
        )
    if not isinstance(lethal, bool):
        raise HarnessRuleError(f"rule[{position}].action lethal must be boolean")
    if max_damage and max_block:
        raise HarnessRuleError(
            f"rule[{position}].action cannot combine max_damage and max_block"
        )
    if lethal and max_block:
        raise HarnessRuleError(
            f"rule[{position}].action cannot combine lethal and max_block"
        )
    if verb is not None and (
        not isinstance(verb, str) or not verb or len(verb) > MAX_TERM_CHARS
    ):
        raise HarnessRuleError(f"rule[{position}].action.verb must be a short string")
    if prefix is not None and (
        not isinstance(prefix, str) or not prefix or len(prefix) > MAX_TERM_CHARS
    ):
        raise HarnessRuleError(f"rule[{position}].action.prefix must be a short string")
    if not isinstance(contains_raw, list) or len(contains_raw) > MAX_SELECTOR_TERMS:
        raise HarnessRuleError(
            f"rule[{position}].action.contains must be a list of at most "
            f"{MAX_SELECTOR_TERMS} strings"
        )
    contains: list[str] = []
    for term in contains_raw:
        if not isinstance(term, str) or not term or len(term) > MAX_TERM_CHARS:
            raise HarnessRuleError(
                f"rule[{position}].action.contains terms must be short non-empty strings"
            )
        contains.append(term)
    if (
        verb is None
        and prefix is None
        and not contains
        and not max_damage
        and not max_block
        and not lethal
    ):
        raise HarnessRuleError(f"rule[{position}].action must constrain at least one term")
    return ActionSelector(
        verb=verb,
        prefix=prefix,
        contains=tuple(contains),
        max_damage=max_damage,
        max_block=max_block,
        lethal=lethal,
    )


def public_features(
    observation: str,
    legal_actions: list[str],
    kind_name: str,
) -> dict[str, Any]:
    """Extract transparent features from the public observation and legal labels."""

    hp = 0
    hp_max = 0
    block = 0
    energy = 0
    energy_max = 0
    playable_cards = 0
    hand_size = 0
    enemy_count = 0
    incoming_damage = 0
    incoming_hits = 0
    in_enemies = False
    for line in observation.splitlines():
        if line.startswith("PLAYER "):
            hp_match = re.search(r"\bHP (\d+)/(\d+)\b", line)
            if hp_match:
                hp, hp_max = int(hp_match.group(1)), int(hp_match.group(2))
            block_match = re.search(r"\bblock=(\d+)\b", line)
            if block_match:
                block = int(block_match.group(1))
            energy_match = re.search(r"\benergy=(\d+)/(\d+)\b", line)
            if energy_match:
                energy, energy_max = int(energy_match.group(1)), int(energy_match.group(2))
        stripped = line.strip()
        if stripped.startswith("card#"):
            hand_size += 1
            if stripped.endswith(" playable"):
                playable_cards += 1
        if stripped == "ENEMIES":
            in_enemies = True
            continue
        if in_enemies:
            if stripped.startswith("creature#"):
                enemy_count += 1
                for match in re.finditer(r"\bdmg (\d+)(?: x(\d+))?", line):
                    hits = int(match.group(2) or 1)
                    incoming_damage += int(match.group(1)) * hits
                    incoming_hits += hits
            elif line and not line.startswith(" "):
                in_enemies = False

    attack_actions = sum(
        1
        for label in legal_actions
        if label.startswith("PLAY_CARD ") and "[Attack]" in label
    )
    block_actions = sum(
        1
        for label in legal_actions
        if label.startswith("PLAY_CARD ") and "Gain" in label and "Block" in label
    )
    block_values = [
        _block_value(label)
        for label in legal_actions
        if label.startswith("PLAY_CARD ") and "Gain" in label and "Block" in label
    ]
    potion_actions = sum(1 for label in legal_actions if label.startswith("USE_POTION "))
    end_turn_index = next(
        (index for index, label in enumerate(legal_actions) if label == "END_TURN"), -1
    )
    unblocked_damage = max(0, incoming_damage - block)
    return {
        "kind": str(kind_name).upper(),
        "hp": hp,
        "hp_max": hp_max,
        "block": block,
        "energy": energy,
        "energy_max": energy_max,
        "hand_size": hand_size,
        "playable_cards": playable_cards,
        "enemy_count": enemy_count,
        "incoming_damage": incoming_damage,
        "incoming_hits": incoming_hits,
        "unblocked_damage": unblocked_damage,
        "attack_actions": attack_actions,
        "block_actions": block_actions,
        "potion_actions": potion_actions,
        "action_count": len(legal_actions),
        "end_turn_index": end_turn_index,
        "lethal_incoming": hp > 0 and unblocked_damage >= hp,
        "has_lethal_attack": any(_is_lethal_attack(label) for label in legal_actions),
        "can_full_block": unblocked_damage > 0
        and any(value >= unblocked_damage for value in block_values),
        "has_end_turn": end_turn_index >= 0,
        "has_potion_action": potion_actions > 0,
    }
