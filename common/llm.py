"""
One function for every LLM call in the project.
Owner: Andrew Cross (C)

Contract:
    chat(provider, model, system, user) -> str
        provider: "groq" (main: openai/gpt-oss-120b), "gemini" or "ollama" (Task 3 second model),
                  "openrouter" (backup only)
        One HTTPS POST per call, temperature=0, responses cached via common.cache.
    parse_json(text, required_fields) -> dict    validate JSON from the model; raise on bad output.
No LangChain / LlamaIndex / agent frameworks.
"""
