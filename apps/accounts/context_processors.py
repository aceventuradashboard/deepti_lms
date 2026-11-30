from django.urls import reverse

from .navigation import NAVIGATION


def navigation(request):
    """Expose the sidebar items for the logged-in user's role to all templates."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}

    current_url_name = None
    match = getattr(request, "resolver_match", None)
    if match is not None:
        current_url_name = (
            f"{match.namespace}:{match.url_name}" if match.namespace else match.url_name
        )

    items = [
        {
            **item,
            "url": reverse(item["url_name"]),
            "is_active": item["url_name"] == current_url_name,
        }
        for item in NAVIGATION.get(user.role, [])
    ]
    return {"sidebar_items": items}
