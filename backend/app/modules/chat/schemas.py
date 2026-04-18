"""Pydantic schemas for the AI fleet-chat bounded context.

Populated by T02 (ai-fleet-chat). T01 leaves this module intentionally
empty — the placeholder route in ``routes.py`` does NOT depend on these
schemas yet so the failing TDD test in ``backend/tests/chat/
test_chat_endpoint.py`` exercises the placeholder body, not a schema
contract.
"""
