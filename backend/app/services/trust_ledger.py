"""Public-event timeline assembled only from stored notices."""

from __future__ import annotations

from app.utils.pagination import paginate


def list_events(repo, page: int, page_size: int, **filters) -> tuple[list[dict], dict]:
    rows = []
    for event in repo.list_trust_events(**filters):
        payload = event.model_dump()
        payload["current_status_implication"] = (
            "This event is stored as current context. Confirm current certification status in CertiTrace."
            if event.event_time_context == "current"
            else "This is a historical notice. It is not, by itself, the manufacturer's current certification status."
        )
        rows.append(payload)
    return paginate(rows, page, page_size)
