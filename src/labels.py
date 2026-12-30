"""The fixed answers that the LLM step can give and that the evaluation scores.

The research matrix is free text, so two correct answers can look different.
Everything that is compared uses these short labels instead.
"""

from __future__ import annotations

from typing import Any

FIELDS = ("auth_methods", "access", "surface", "mcp", "verdict")
LIST_FIELDS = ("auth_methods", "surface")

# Allowed answers per field, with the meaning that the model is given.
CHOICES: dict[str, dict[str, str]] = {
    "auth_methods": {
        "oauth2": "requests can be authenticated with an OAuth 2 access token",
        "key_or_token": "requests can be authenticated with a key or token that the developer creates "
        "(API key, secret key, client ID and secret, personal, bot or workspace token)",
        "other": "another method, such as basic auth, a key-pair JWT or signed requests",
    },
    "access": {
        "self_serve": "a new developer can get working credentials alone; a sandbox, trial or free tier counts",
        "gated": "credentials first need a paid plan, a vendor review, a sales contact or a customer account",
        "no_public_access": "the vendor offers no public API access",
        "unknown": "the pages do not say",
    },
    "surface": {
        "http": "a documented REST or other HTTP API that is not GraphQL",
        "graphql": "a documented GraphQL API",
    },
    "mcp": {
        "official": "the vendor itself publishes or hosts an MCP server",
        "none": "the pages show no MCP server from the vendor",
    },
    "verdict": {
        "ready": "a toolkit can be built and used with self-serve credentials; verifying the account, a review for "
        "the vendor's marketplace or the approval of a customer's own admin is not a gate",
        "ready_with_gate": "building and testing can start, but production use first needs the vendor's review, "
        "a paid plan or an account that an admin sets up",
        "outreach": "nothing can be built or tested before a paid subscription, a partner approval or a contract",
        "not_buildable": "there is no public API to build on",
        "unknown": "the pages do not say",
    },
}

# "other" is a valid answer but it is not scored: the matrix lists rare methods unevenly.
SCORED_AUTH = {"oauth2", "key_or_token"}

# The wording that the CSV and the case-study page already use.
TEXT = {
    "auth_methods": {"oauth2": "OAuth2", "key_or_token": "API key or token", "other": "Other"},
    "access": {
        "self_serve": "Self-serve signup/developer path indicated",
        "gated": "Paid, review or customer gate before credentials are issued",
        "no_public_access": "No public/self-serve path verified.",
        "unknown": "Access path unclear from fetched docs.",
    },
    "surface": {"http": "REST", "graphql": "GraphQL"},
    "mcp": {"official": "Official MCP server documented.", "none": "No MCP signal found in fetched docs."},
    "verdict": {
        "ready": "Ready",
        "ready_with_gate": "Ready with gate",
        "outreach": "Outreach needed",
        "not_buildable": "Not buildable yet",
        "unknown": "Investigate further",
    },
}


def answer_schema() -> dict[str, Any]:
    """JSON schema of the LLM step's answer. Strict mode allows no other keys or values."""
    properties: dict[str, Any] = {"what_it_does": {"type": "string"}}
    for field in FIELDS:
        choice = {"type": "string", "enum": list(CHOICES[field])}
        properties[field] = {"type": "array", "items": choice} if field in LIST_FIELDS else choice
    properties["blocker"] = {"type": "string"}
    properties["confidence"] = {"type": "string", "enum": ["High", "Medium", "Low"]}
    properties["evidence"] = {"type": "array", "items": {"type": "string"}}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def describe_choices() -> str:
    """The label meanings as text for the prompt."""
    lines = []
    for field in FIELDS:
        kind = "every one that applies, or an empty list" if field in LIST_FIELDS else "exactly one"
        lines.append(f"{field} ({kind}):")
        lines.extend(f"  {label}: {meaning}" for label, meaning in CHOICES[field].items())
    return "\n".join(lines)


def check_answer(answer: Any) -> dict[str, Any]:
    """Return the answer if it has the fixed shape, else raise ValueError."""
    schema = answer_schema()
    if not isinstance(answer, dict) or set(answer) != set(schema["required"]):
        raise ValueError("the answer does not have exactly the expected keys")
    for key, rule in schema["properties"].items():
        value = answer[key]
        if rule["type"] == "array":
            items = rule["items"]
            if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                raise ValueError(f"{key} is not a list of strings")
            bad = [item for item in value if "enum" in items and item not in items["enum"]]
        elif not isinstance(value, str):
            raise ValueError(f"{key} is not a string")
        else:
            bad = [value] if "enum" in rule and value not in rule["enum"] else []
        if bad:
            raise ValueError(f"{key} has an unknown value: {bad[0]!r}")
    return answer


def to_text(field: str, value: str | list[str]) -> str:
    """Turn labels into the wording of the CSV."""
    if field == "auth_methods":
        return "; ".join(TEXT[field][label] for label in value) or "Unknown / not verified"
    if field == "surface":
        return f"Documented API: {', '.join(TEXT[field][label] for label in value)}." if value else (
            "No public API surface verified."
        )
    return TEXT[field][value]


def label_text(field: str, value: str | list[str]) -> str:
    """One comparable string per answer: the scored labels, sorted, or the single label."""
    if isinstance(value, str) == (field in LIST_FIELDS):
        raise TypeError(f"{field} has the wrong type: {value!r}")
    if field == "auth_methods":
        value = [label for label in value if label in SCORED_AUTH]
    if field in LIST_FIELDS:
        return "; ".join(sorted(set(value))) or "none_found"
    return str(value)


def keyword_labels(terms: dict[str, list[str]], access: str, mcp: str, verdict: str) -> dict[str, Any]:
    """Translate the keyword version's output into the same labels."""
    auth = []
    if "OAuth2" in terms:
        auth.append("oauth2")
    if "API key" in terms or "Bearer token" in terms:
        auth.append("key_or_token")
    if access.startswith("Self-serve"):
        access_label = "self_serve"
    elif access.startswith("No "):
        access_label = "no_public_access"
    elif "gate indicated" in access:
        access_label = "gated"
    else:
        access_label = "unknown"
    return {
        "auth_methods": auth,
        "access": access_label,
        "surface": [label for name, label in (("REST", "http"), ("GraphQL", "graphql")) if name in terms],
        "mcp": "official" if mcp.startswith("MCP/server-card") else "none",
        "verdict": {text: label for label, text in TEXT["verdict"].items()}[verdict],
    }
