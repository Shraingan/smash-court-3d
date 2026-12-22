"""Computer players: AIController (one per computer-controlled athlete) and TeamBrain (doubles tactics)."""
from .controller import AIController
from .doubles import TeamBrain

__all__ = ["AIController", "TeamBrain"]
