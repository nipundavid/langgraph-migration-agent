"""Play the human reviewer through the coordinator's public pause-and-resume path."""


def migrate_and_review(coordinator, *args, approve=lambda path: True, **kwargs):
    paused = coordinator.migrate(*args, **kwargs)
    assert paused.status == "pending_review"
    return coordinator.resume(
        paused.candidate_path,
        {path: approve(path) for path in paused.pending_reviews},
    )
