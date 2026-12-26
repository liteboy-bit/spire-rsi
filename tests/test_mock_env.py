from spire_rsi.envs.mock import MockEnv


def test_mock_env_win() -> None:
    env = MockEnv()
    obs = env.reset(seed=0)
    assert obs.episode_id == 1
    assert [action.id for action in obs.legal_actions] == [0, 1, 2]

    result = env.step(obs.episode_id, 0)
    assert result.done
    assert result.reward == 1.0
    assert result.observation is None


def test_mock_env_keeps_episode_identity() -> None:
    env = MockEnv()
    obs = env.reset(seed=1)
    first = env.step(obs.episode_id, 0)
    assert not first.done
    assert first.observation is not None
    assert first.observation.episode_id == obs.episode_id
    assert first.observation.step_id == 1

    second = env.step(obs.episode_id, 1)
    assert second.done
    assert second.reward == 1.0
