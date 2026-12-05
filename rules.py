"""Pure rule-validation functions for Klondike Solitaire."""

from card import Card, Rank, Suit


def is_valid_tableau_sequence(cards: list[Card]) -> bool:
    """Check if cards form a face-up, alternating, descending sequence."""
    if not cards:
        return False

    if any(not card.face_up for card in cards):
        return False

    for upper_card, lower_card in zip(cards, cards[1:]):
        if upper_card.color == lower_card.color:
            return False
        if lower_card.rank != upper_card.rank - 1:
            return False

    return True


def can_move_to_foundation(
    card: Card,
    target_suit: Suit,
    foundation_pile: list[Card],
) -> bool:
    """Check if a single face-up card can be placed onto a foundation pile."""
    if not card.face_up or card.suit != target_suit:
        return False

    if not foundation_pile:
        return card.rank == Rank.ACE

    top_card = foundation_pile[-1]
    return card.rank == top_card.rank + 1


def can_move_to_tableau(
    moving_cards: list[Card],
    target_column: list[Card],
) -> bool:
    """Check if one or more cards can be placed onto a tableau column."""
    if not is_valid_tableau_sequence(moving_cards):
        return False

    base_card = moving_cards[0]
    if not target_column:
        return base_card.rank == Rank.KING

    target_top = target_column[-1]
    if not target_top.face_up:
        return False

    return (
        base_card.color != target_top.color
        and base_card.rank == target_top.rank - 1
    )


def can_draw_from_stock(stock: list[Card], waste: list[Card]) -> bool:
    """Check if the player can draw from stock or recycle the waste pile."""
    return bool(stock or waste)
