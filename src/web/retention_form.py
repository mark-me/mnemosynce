"""The four numbers of ``retention`` as form fields, and back, for the task form and the
General page (``_retention_fields.html``)."""

from collections.abc import Mapping

from backup_server.retention import RULES
from web.config_text import number

# Per rule the name of its field
FIELDS = {rule: f"keep_{rule}" for rule in RULES}


def form_values(settings: dict) -> dict:
    """The fields for the ``retention`` in *settings*; empty for a number that is not set."""
    own = settings.get("retention")
    own = own if isinstance(own, dict) else {}
    return {field: "" if own.get(rule) is None else str(own[rule])
            for rule, field in FIELDS.items()}


def setting(form: Mapping, current: dict):
    """``retention`` from the form's values; None to leave it out. A form without the fields,
    as in the setup wizard, leaves it as it is in *current*, and a name in it that is none of
    the four stays, for the checks to refuse."""
    had = current.get("retention")
    if not any(field in form for field in FIELDS.values()):
        return had
    others = {name: value for name, value in had.items() if name not in RULES} \
        if isinstance(had, dict) else {}
    chosen = {rule: value for rule, field in FIELDS.items()
              if (value := number(form.get(field))) is not None}
    return chosen | others or ({} if had == {} else None)
