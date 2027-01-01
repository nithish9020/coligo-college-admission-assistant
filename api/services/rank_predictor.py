"""The counselling round and rank range of a cutoff, from the official schedule.

The state publishes ranks by round only. A closer rank, or a community rank,
would be a guess, so neither is given.
"""

from typing import Any

from api.services.tnea_2026 import ROUNDS, YEAR, indian, round_for


def predict_tnea_rank(cutoff: float) -> dict[str, Any] | None:
    """None below the lowest mark that was called for counselling."""
    found = round_for(cutoff)
    if found is None:
        return None
    return {
        "round_number": found.number,
        "overall_rank_min": found.first_rank,
        "overall_rank_max": found.last_rank,
        "mark_high": found.high,
        "mark_low": found.low,
    }


def format_rank_prediction_message(cutoff: float) -> str:
    found = predict_tnea_rank(cutoff)
    if found is None:
        return (
            f"*Your cutoff: {cutoff:g} / 200*\n\n"
            f"Round 3, the last round of TNEA {YEAR}, went down to "
            f"{ROUNDS[-1].low:g}. Ask about supplementary counselling on "
            "tneaonline.org."
        )
    return (
        f"*Your cutoff: {cutoff:g} / 200*\n\n"
        f"• *Round:* {found['round_number']}\n"
        f"• *General rank in this round:* {indian(found['overall_rank_min'])} to "
        f"{indian(found['overall_rank_max'])}\n"
        f"• *Marks in this round:* {found['mark_high']:g} to "
        f"{found['mark_low']:g}\n\n"
        f"These are the official TNEA {YEAR} figures. They change every year. Your "
        "own rank and community rank come with the rank list on tneaonline.org."
    )
