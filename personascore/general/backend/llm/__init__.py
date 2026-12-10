# pyright: strict
"""Calling Claude on Vertex AI through Pydantic AI, and the log of every call (`llm_calls`).

runtime.py runs the agents (defined beside the code that uses them), errors.py says which failures are an outage,
ledger.py logs every request, and llm_testing.py holds the test doubles. See AGENTS.md, "Calling the model".
"""
