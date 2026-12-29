from spire_rsi.llm.run_concepts import (
    ExplicitRunVocabulary,
    card_concepts,
    concept_dim,
    concept_names,
    concept_sources,
    encode_concepts,
    extract_concepts,
)
from spire_rsi.llm.run_state import RunEntity, RunState


class FakeRenderer:
    def __init__(self):
        self.meta = {
            1: {
                "type": "Attack",
                "text": "Deal 5 damage 2 times. Apply 1 Vulnerable.",
                "energy_cost": 1,
                "gains_block": False,
                "keywords": [],
                "tags": ["Strike"],
                "vars": {},
            },
            2: {
                "type": "Skill",
                "text": "Gain 5 Block. Draw 2 cards.",
                "energy_cost": 1,
                "gains_block": True,
                "keywords": [],
                "tags": [],
                "vars": {},
            },
            3: {
                "type": "Power",
                "text": "Whenever you Exhaust a card, gain 1 Strength.",
                "energy_cost": 2,
                "gains_block": False,
                "keywords": ["Exhaust"],
                "tags": [],
                "vars": {},
            },
        }

    def _card_meta(self, card_id, upgrade):
        return self.meta.get(card_id, {})


def _state():
    return RunState(
        hp=40,
        max_hp=80,
        gold=150,
        act_index=1,
        act_floor=5,
        total_floor=20,
        ascension=10,
        deck_count=5,
        cards=(
            RunEntity("card", 1, "Multi", 1, 0),
            RunEntity("card", 2, "BlockDraw", 1, 0),
            RunEntity("card", 3, "ExhaustPower", 1, 0),
        ),
        relics=(RunEntity("relic", 10, "Relic"),),
        potions=(RunEntity("potion", 20, "Potion"),),
    )


def test_concepts_are_named_and_bounded():
    assert concept_dim() == len(concept_names())
    state = _state()
    renderer = FakeRenderer()
    values = extract_concepts(state, renderer)
    assert set(values) == set(concept_names())
    assert values["hp_fraction"] == 0.5
    assert values["attack_count"] == 1 / 3
    assert values["block_count"] == 1 / 3
    assert values["draw_count"] == 1 / 3
    assert values["strength_count"] == 1 / 3
    assert values["vulnerable_count"] == 1 / 3
    assert values["multi_hit_count"] == 1 / 3
    assert values["exhaust_count"] == 1 / 3
    assert values["high_cost_count"] == 1 / 3


def test_concept_sources_and_encoding():
    state = _state()
    renderer = FakeRenderer()
    sources = concept_sources(state, renderer, "multi_hit_count")
    assert [item["name"] for item in sources] == ["Multi"]
    vector, tokens = encode_concepts(state, renderer)
    assert vector.shape == (concept_dim(),)
    assert len(tokens) == concept_dim()
    assert any(token.startswith("multi_hit_count=") for token in tokens)


def test_explicit_vocabulary_has_no_collisions():
    state = _state()
    vocab = ExplicitRunVocabulary.from_states([state])
    assert vocab.card_ids == (1, 2, 3)
    assert vocab.relic_ids == (10,)
    assert vocab.potion_ids == (20,)
    vector, tokens = vocab.encode(state)
    assert vector.shape == (len(vocab.feature_names()),)
    assert vector[0] == 1 / 3
    assert vector[3] == 1.0
    assert vector[4] == 1.0
    assert "card:1=0.333" in tokens
    restored = ExplicitRunVocabulary.from_dict(vocab.to_dict())
    assert restored == vocab


def test_card_concepts_use_public_metadata():
    renderer = FakeRenderer()
    card = RunEntity("card", 1, "Multi", 1, 0)
    memberships = card_concepts(card, renderer)
    assert memberships["attack"] == 1
    assert memberships["multi_hit"] == 1
    assert memberships["vulnerable"] == 1
    assert memberships["block"] == 0
