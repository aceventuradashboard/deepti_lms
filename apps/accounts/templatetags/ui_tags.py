"""Template helpers shared by every portal (load with `{% load ui_tags %}`)."""
from django import template
from django.forms import (
    CheckboxInput,
    CheckboxSelectMultiple,
    RadioSelect,
    Select,
    SelectMultiple,
)

register = template.Library()


@register.filter
def bootstrap_field(bound_field):
    """Render a form field with Bootstrap classes and accessibility attributes."""
    widget = bound_field.field.widget

    if isinstance(widget, (RadioSelect, CheckboxSelectMultiple)):
        return bound_field.as_widget()

    if isinstance(widget, CheckboxInput):
        base_class = "form-check-input"
    elif isinstance(widget, (Select, SelectMultiple)):
        base_class = "form-select"
    else:
        base_class = "form-control"

    classes = set(widget.attrs.get("class", "").split())
    classes.add(base_class)
    attrs = {}

    describedby = []
    if bound_field.help_text:
        describedby.append(f"{bound_field.auto_id}_help")
    if bound_field.errors:
        classes.add("is-invalid")
        attrs["aria-invalid"] = "true"
        describedby.append(f"{bound_field.auto_id}_error")
    if describedby:
        attrs["aria-describedby"] = " ".join(describedby)

    attrs["class"] = " ".join(sorted(classes))
    return bound_field.as_widget(attrs=attrs)


@register.simple_tag(takes_context=True)
def query_transform(context, **kwargs):
    """Return the current query string with the given parameters replaced."""
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        query[key] = value
    return query.urlencode()
