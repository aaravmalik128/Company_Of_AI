"""The Manager: the front door of the company."""

from .agent import Manager
from .card import Card, Cards
from .history import Days

__all__ = ["Card", "Cards", "Days", "Manager"]
