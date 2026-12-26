from spire_rsi.floor_progress import FloorProgress


def test_floor_progress_keeps_furthest_floor() -> None:
    progress = FloorProgress()
    progress.observe(1)
    progress.observe(5)
    progress.observe(4)

    assert progress.furthest_floor == 5
    assert progress.final_floor == 4
    assert progress.as_summary_fields() == {
        "furthest_floor": 5,
        "final_floor": 4,
    }
