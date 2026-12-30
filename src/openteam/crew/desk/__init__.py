"""Channel agents: an always-on helper that answers in a channel of a chat app, and asks the core team when it is not sure.

A chat door hands over what is written in the channels that an agent watches, and posts what this module queues. The
answering turn is one read-only member with one tool, `submit_answer`, that reads a private copy of the named sources:
nothing else is in that folder, so nothing else can be read or quoted. Code, not the model, checks every quote, and only
a turn that saw nothing internal may be posted without a person.
"""
from .routes import cli  # noqa: F401
from .run import SUBMIT  # noqa: F401
from .service import Desk, of  # noqa: F401
