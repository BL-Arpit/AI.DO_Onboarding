from contextvars import ContextVar

request_id = ContextVar("request_id", default="-")

actor_context = ContextVar('authenticated_actor', default=None)

pending_invite_links = ContextVar('pending_invite_links', default=None)
