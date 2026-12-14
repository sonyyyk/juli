"""The incident context for the incident chat (M5 specification, section 3.1).

English text about one incident with short aliases instead of uuids (O1, H1, A1,
E1), because a 4B model does not copy uuids reliably. The ``AliasMap`` and the
``IncidentState`` used to validate the model's proposals come with the text, built
from the same records, so an alias always means what the model was shown.

Limit: ``JULI_INCIDENT_CONTEXT_MAX_CHARS`` (default 6000). When the text is longer,
the oldest events go first, then the oldest observations. Hypotheses, evidence,
checks and links are never cut: they are what the proposals refer to.

``build_incident_context`` is a pure function; ``load_incident_context`` reads the
records through the repository.
"""

from dataclasses import dataclass
import json
from typing import Any

from app.memory.claims import format_claim
from app.memory.models import parse_utc
from app.memory.proposals import (
    AliasMap, IncidentState, build_alias_map, incident_state,
)

DEFAULT_INCIDENT_CONTEXT_MAX_CHARS = 6000
# What no read tool measures (M5b: a model claimed that get_system_state checks "cooling and
# sensors"). A test keeps this list apart from what the tools return.
NOT_MEASURED = ("temperature", "fan speed", "battery", "power draw", "GPU load",
                "CPU frequency", "disk health (SMART)", "logs", "services", "containers")
OMITTED = "  ({count} older {what} omitted)"


@dataclass(frozen=True)
class IncidentContext:
    text: str
    aliases: AliasMap
    state: IncidentState


@dataclass(frozen=True)
class IncidentRecords:
    """What the context is built from (all of one incident, oldest first)."""

    incident: Any
    observations: list[Any]
    hypotheses: list[Any]
    actions: list[Any]
    evidence: list[Any]
    links: list[Any]                       # live evidence -> hypothesis links
    link_reasons: dict[str, str | None]    # relation id -> why
    events: list[Any]
    read_tools: dict[str, dict[str, Any]]  # tool name -> its registry metadata


def get_incident_context_max_chars() -> int:
    from app.config import _positive_int

    return _positive_int("JULI_INCIDENT_CONTEXT_MAX_CHARS", DEFAULT_INCIDENT_CONTEXT_MAX_CHARS)


def load_incident_context(repository, incident_id: str,
                          max_chars: int | None = None) -> IncidentContext:
    """Read one incident's records and build its context."""
    from app.memory.diagnostics import read_tool_names
    from app.tools.registry import get_tool_metadata

    hypotheses = repository.list_for_incident("hypothesis", incident_id)
    links = [link for item in hypotheses for link in repository.list_relations("hypothesis",
                                                                                item.id)
             if link.relation in ("supports", "contradicts") and link.status != "refuted"
             and link.src_type == "evidence" and link.dst_id == item.id]
    reasons = repository.relation_reasons([link.id for link in links])
    records = IncidentRecords(
        incident=repository.get("incident", incident_id),
        observations=repository.list_for_incident("observation", incident_id),
        hypotheses=hypotheses,
        actions=repository.list_for_incident("diagnostic_action", incident_id),
        evidence=repository.list_for_incident("evidence", incident_id),
        links=links,
        link_reasons={key: value.get("why") for key, value in reasons.items()},
        events=repository.list_incident_events(incident_id),
        read_tools={name: get_tool_metadata(name) or {} for name in read_tool_names()},
    )
    return build_incident_context(records, max_chars)


def build_incident_context(records: IncidentRecords,
                           max_chars: int | None = None) -> IncidentContext:
    limit = get_incident_context_max_chars() if max_chars is None else max_chars
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("max_chars must be a positive integer")
    aliases = build_alias_map(records.observations, records.hypotheses, records.actions,
                              records.evidence)
    state = incident_state(records.incident.status, records.hypotheses,
                           [(link.src_id, link.dst_id) for link in records.links], aliases)

    head = _head(records.incident)
    observations = [_observation(aliases, item) for item in records.observations]
    fixed = [
        _section("Hypotheses", [_hypothesis(aliases, item) for item in records.hypotheses]),
        _section("Evidence", [_evidence(aliases, item, records.actions)
                              for item in records.evidence]),
        _section("Checks", [_action(aliases, item) for item in records.actions]),
        _section("Links", [_link(aliases, item, records.link_reasons.get(item.id))
                           for item in records.links]),
    ]
    events = [_event(aliases, item) for item in records.events]
    tools = ("Read tools you may propose (put only the name in \"tool\" and the "
             "parameters in \"parameters\"); each returns only what is listed:\n"
             + "\n".join(_tool(name, spec) for name, spec in records.read_tools.items())
             + "\nJULI does not measure: " + ", ".join(NOT_MEASURED) + ".")

    def render(event_lines: list[str], dropped_events: int, observation_lines: list[str],
               dropped_observations: int) -> str:
        parts = [head,
                 _section("Observations", observation_lines, dropped_observations,
                          "observations"),
                 *fixed,
                 _section("Events (oldest first)", event_lines, dropped_events, "events"),
                 tools]
        return "\n".join(parts)

    # Cut the oldest events first, then the oldest observations.
    dropped_events = dropped_observations = 0
    text = render(events, 0, observations, 0)
    while len(text) > limit and dropped_events < len(events):
        dropped_events += 1
        text = render(events[dropped_events:], dropped_events, observations, 0)
    while len(text) > limit and dropped_observations < len(observations):
        dropped_observations += 1
        text = render(events[dropped_events:], dropped_events,
                      observations[dropped_observations:], dropped_observations)
    return IncidentContext(text=text, aliases=aliases, state=state)


# --- lines ---------------------------------------------------------------------------------


def _head(incident) -> str:
    return (f"Incident: {_quote(incident.title)} ({incident.status}). "
            f"Symptom (the user's words): {_quote(incident.symptom_text)}")


def _section(title: str, lines: list[str], dropped: int = 0, what: str = "") -> str:
    body = ([OMITTED.format(count=dropped, what=what)] if dropped else []) + lines
    return f"{title}:\n" + ("\n".join(body) if body else "  none")


def _observation(aliases: AliasMap, item) -> str:
    return (f"  {aliases.alias_of(item.id)} [{item.kind}] {_one_line(item.statement)} "
            f"({item.freshness}, {_time(item.observed_at)})")


def _hypothesis(aliases: AliasMap, item) -> str:
    claim = f" claim: {format_claim(item.claim)}" if item.claim else ""
    return (f"  {aliases.alias_of(item.id)} [{item.status}, origin {item.origin}] "
            f"{_quote(item.statement)}{claim}")


def _evidence(aliases: AliasMap, item, actions: list) -> str:
    source = ""
    if item.source_type == "tool_result":
        action = next((a for a in actions if a.tool_result_id == item.source_ref), None)
        if action is not None:
            source = (f"check {aliases.alias_of(action.id)} {action.tool_name}"
                      f"{_params(action.parameters)}, ")
    elif item.source_type == "observation":
        source = f"from {aliases.alias_of(item.source_ref) or 'an observation'}, "
    else:
        source = "from the user, "
    return (f"  {aliases.alias_of(item.id)} ({source}{item.quality}, {_time(item.created_at)}) "
            f"{_one_line(item.summary)}")


def _action(aliases: AliasMap, item) -> str:
    tests = (f" tests {aliases.alias_of(item.hypothesis_id)}"
             if item.hypothesis_id and aliases.alias_of(item.hypothesis_id) else "")
    return (f"  {aliases.alias_of(item.id)} {item.tool_name}{_params(item.parameters)} "
            f"{item.status}, by {item.initiator}{tests}")


def _link(aliases: AliasMap, item, why: str | None) -> str:
    reason = f", why: {_quote(why)}" if why else ""
    return (f"  {aliases.alias_of(item.src_id) or item.src_id} {item.relation} "
            f"{aliases.alias_of(item.dst_id) or item.dst_id} ({item.created_by}{reason})")


def _event(aliases: AliasMap, item) -> str:
    name = aliases.alias_of(item.entity_id) or item.entity_type
    change = ""
    if item.old_value and item.new_value:
        change = f" {item.old_value} -> {item.new_value}"
    elif item.new_value:
        change = f" {item.new_value}"
    return f"  {_time(item.at)} {name} {item.event}{change} by {item.actor}"


def _tool(name: str, metadata: dict[str, Any]) -> str:
    parameters = []
    for key, details in (metadata.get("parameters") or {}).items():
        if details.get("choices"):
            kind = "|".join(details["choices"])
        elif details.get("type") == "integer" and "minimum" in details:
            kind = f"{details['minimum']}..{details.get('maximum', '')}"
        else:
            kind = str(details.get("type", "value"))
        optional = "" if details.get("required") else ", optional"
        parameters.append(f"{key} ({kind}{optional})")
    returns = metadata.get("returns") or metadata.get("description") or ""
    return (f"  {name} returns: {returns}; parameters: "
            + ("; ".join(parameters) if parameters else "none"))


def _params(parameters: dict[str, Any]) -> str:
    return (" " + " ".join(f"{key}={value}" for key, value in parameters.items())
            if parameters else "")


def _time(value: str | None) -> str:
    moment = parse_utc(value)
    return moment.strftime("%m-%d %H:%M") if moment else "unknown time"


def _quote(text: str | None) -> str:
    return json.dumps(_one_line(text or ""), ensure_ascii=False)


def _one_line(text: str) -> str:
    return " ".join(str(text).split())
