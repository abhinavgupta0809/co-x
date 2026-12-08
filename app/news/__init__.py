"""Role-aware news: saved items, fixed routing, and the inside half joined at view time.

No model call happens when a card is built.
"""

from app.news.cards import cards, shared_card  # noqa: F401
from app.news.join import inside_half  # noqa: F401
from app.news.routing import route  # noqa: F401
