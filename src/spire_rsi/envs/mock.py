"""A tiny deterministic environment for smoke-testing the interfaces.

It is not a game model and is not used for research results. It exists so that
the runner, logging, and RSI scaffold can be tested without the Spire runtime.
"""

from __future__ import annotations

from ..interfaces import Action, Observation, StepResult


class MockEnv:
    def __init__(self) -> None:
        self._episode_id = 0
        self._step_id = 0
        self._target = 0
        self._done = True
        self._won = False

    def _actions(self) -> tuple[Action, ...]:
        return tuple(
            Action(id=index, label=label, kind="mock")
            for index, label in enumerate(("left", "center", "right"))
        )

    def reset(self, seed: int, character: str | None = None, ascension: int = 0) -> Observation:
        self._episode_id += 1
        self._step_id = 0
        self._target = seed % 3
        self._done = False
        self._won = False
        return Observation(
            episode_id=self._episode_id,
            step_id=self._step_id,
            public_state={
                "character": character or "mock",
                "ascension": ascension,
                "turn": 0,
                "target_mod_3": self._target,
            },
            legal_actions=self._actions(),
        )

    def step(self, episode_id: int, action_id: int) -> StepResult:
        if episode_id != self._episode_id:
            raise ValueError(f"unknown episode_id: {episode_id}")
        if self._done:
            raise RuntimeError("episode already finished")
        if action_id not in (0, 1, 2):
            raise ValueError(f"illegal action_id: {action_id}")

        self._step_id += 1
        self._won = action_id == self._target
        self._done = self._won or self._step_id >= 2
        if self._done:
            obs = None
        else:
            obs = Observation(
                episode_id=self._episode_id,
                step_id=self._step_id,
                public_state={
                    "character": "mock",
                    "ascension": 0,
                    "turn": self._step_id,
                    "target_mod_3": self._target,
                },
                legal_actions=self._actions(),
            )
        return StepResult(
            observation=obs,
            reward=1.0 if self._won else 0.0,
            done=self._done,
            info={"won": self._won, "steps": self._step_id},
        )

    def close(self) -> None:
        return None
