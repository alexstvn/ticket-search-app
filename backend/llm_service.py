"""
LLM client for query rewriting and match rationale.
Supports two providers:
  - Azure OpenAI (cloud)  — set AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_API_KEY
  - Ollama (local)        — install Ollama, pull a model, set OLLAMA_MODEL if needed

Both fall back silently (return empty string) when unavailable.
"""

import config

# ---------------------------------------------------------------------------
# Azure OpenAI client
# ---------------------------------------------------------------------------
try:
    from openai import AzureOpenAI as _AzureOpenAI
    _azure_client = _AzureOpenAI(
        azure_endpoint=config.AZURE_OPENAI_ENDPOINT,
        api_key=config.AZURE_OPENAI_API_KEY,
        api_version=config.AZURE_OPENAI_API_VERSION,
    ) if config.AZURE_OPENAI_ENDPOINT and config.AZURE_OPENAI_API_KEY else None
except Exception:
    _azure_client = None

# ---------------------------------------------------------------------------
# Ollama client (uses OpenAI-compatible API at localhost:11434)
# ---------------------------------------------------------------------------
try:
    from openai import OpenAI as _OpenAI
    _ollama_client = _OpenAI(
        base_url=f"{config.OLLAMA_BASE_URL}/v1",
        api_key="ollama",  # Ollama doesn't require a real key
    )
except Exception:
    _ollama_client = None


def azure_configured() -> bool:
    """Returns True only if Azure credentials are set AND a test call succeeds."""
    if _azure_client is None:
        return False
    try:
        _azure_client.chat.completions.create(
            model=config.AZURE_OPENAI_DEPLOYMENT,
            messages=[{"role": "user", "content": "hi"}],
            max_tokens=1,
            timeout=8,
        )
        return True
    except Exception as e:
        err = str(e).lower()
        # Rate-limit or service-busy means credentials ARE valid — just throttled
        if "429" in err or "rate" in err or "quota" in err:
            return True
        return False


def ollama_configured() -> bool:
    """Returns True if Ollama is reachable and has at least one model."""
    if _ollama_client is None:
        return False
    try:
        import urllib.request
        with urllib.request.urlopen(f"{config.OLLAMA_BASE_URL}/api/tags", timeout=2) as resp:
            import json
            data = json.loads(resp.read())
            models = data.get("models", [])
            return len(models) > 0
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------
_REWRITE_SYSTEM = (
    "You are a search assistant for an IT helpdesk ticket database. "
    "Rewrite user queries as short, keyword-rich phrases that maximise semantic "
    "similarity to IT ticket descriptions."
)

_REWRITE_USER = """\
Rewrite the following query as a short keyword-rich phrase for semantic search.
Rules:
- Include synonyms for the core technical concept
- Keep domain abbreviations as-is (e.g. ALIP, NIGO, SSN, SS#)
- Remove filler words (please, help me, can you, etc.)
- Output ONLY the rewritten phrase — no explanation, no quotes, no trailing punctuation
- Preserve important field names like SSN / SS# exactly
- Keep it under 25 words

User query: {query}
Rewritten query:"""

_RATIONALE_SYSTEM = (
    "You are an assistant that explains why an IT helpdesk ticket matches a search query."
)

_RATIONALE_USER = """\
Given a search query and an IT helpdesk ticket, output 4-7 keywords that are present \
in or directly supported by the TICKET content and explain the semantic match.
Do NOT use words from the query that do not appear in or relate to the ticket content.
Output ONLY the keywords — no explanation, no full sentence, no punctuation, no numbers.
Format: [keyword1] | [keyword2], etc.

Query: {query}
Ticket title: {short_desc}
Ticket details: {description}
Work and comments: {work_comments}
Match keywords (from ticket only):"""


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _azure_chat(system: str, user: str, max_tokens: int) -> str:
    if _azure_client is None:
        return ""
    try:
        response = _azure_client.chat.completions.create(
            model=config.AZURE_OPENAI_DEPLOYMENT,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.1,
            max_tokens=max_tokens,
            timeout=config.AZURE_OPENAI_TIMEOUT,
        )
        return response.choices[0].message.content.strip()
    except Exception:
        return ""


def _ollama_chat(system: str, user: str, max_tokens: int) -> str:
    if _ollama_client is None:
        return ""
    try:
        response = _ollama_client.chat.completions.create(
            model=config.OLLAMA_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.1,
            max_tokens=max_tokens,
            timeout=config.OLLAMA_TIMEOUT,
        )
        return response.choices[0].message.content.strip()
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def rewrite_query(query: str, provider: str = "azure") -> str:
    """
    Return an LLM-rewritten version of `query` suited for semantic search.
    Returns the original query unchanged if the provider is unavailable.
    provider: "azure" | "ollama"
    """
    fn = _ollama_chat if provider == "ollama" else _azure_chat
    result = fn(_REWRITE_SYSTEM, _REWRITE_USER.format(query=query), max_tokens=60)
    return result if result else query


def get_match_rationale(
    query: str,
    ticket_short_desc: str,
    ticket_description: str,
    work_comments: str,
    provider: str = "azure",
) -> str:
    """
    Returns a short keyword phrase explaining why the ticket matched the query.
    Returns an empty string if the provider is unavailable.
    provider: "azure" | "ollama"
    """
    fn = _ollama_chat if provider == "ollama" else _azure_chat
    return fn(
        _RATIONALE_SYSTEM,
        _RATIONALE_USER.format(
            query=query,
            short_desc=ticket_short_desc,
            description=ticket_description[:400],
            work_comments=work_comments,
        ),
        max_tokens=40,
    )
