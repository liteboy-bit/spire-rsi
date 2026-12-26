from spire_rsi.envs.spire_host_batch import HostSlot, SpireHostBatchEnv


class _Frame:
    def __init__(self, terminal: bool = False) -> None:
        self.is_terminal = terminal
        self.result = 1 if terminal else 0


class _Host:
    def __init__(self) -> None:
        self.pid = 123
        self.steps: list[int] = []
        self.closed = False

    def step(self, action: int) -> _Frame:
        self.steps.append(action)
        return _Frame(terminal=action == 1)

    def close(self) -> None:
        self.closed = True


def _env_with_slots() -> tuple[SpireHostBatchEnv, list[_Host]]:
    env = object.__new__(SpireHostBatchEnv)
    env.workers = 2
    hosts = [_Host(), _Host(), _Host()]
    env._slots = [
        HostSlot(index=0, seed=11, host=hosts[0], frame=_Frame()),
        None,
        HostSlot(
            index=2,
            seed=13,
            host=hosts[2],
            frame=_Frame(terminal=True),
            terminal=True,
        ),
    ]
    return env, hosts


def test_step_many_skips_released_and_terminal_slots() -> None:
    env, hosts = _env_with_slots()
    frames = env.step_many([0, 7, 2])
    assert len(frames) == 3
    assert hosts[0].steps == [0]
    assert hosts[1].steps == []
    assert hosts[2].steps == []
    assert frames[0] is not None
    assert frames[1] is None
    assert frames[2] is not None


def test_step_many_rejects_misaligned_actions() -> None:
    env, _ = _env_with_slots()
    try:
        env.step_many([0])
    except ValueError as exc:
        assert "align" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_release_closes_host_and_clears_slot() -> None:
    env, hosts = _env_with_slots()
    env.release([0, 1, 99])
    assert hosts[0].closed is True
    assert env.slots[0] is None
    assert env.slots[1] is None
    assert env.slots[2] is not None
