"""
Example strategies. Copy this file to strategies.py and put your own in it.
strategies.py is kept out of the repository; on GitHub Actions it comes from
the KALSHI_STRATEGIES secret.

Each strategy gets the recent settled windows, oldest first, as a list of
{"up": bool, "move": float or None}, where "move" is the fractional price
change over the window (0.002 = 0.2%). It returns "yes" (bet the price ends
up), "no" (bet it ends down) or None (no trade this window).
"""


def always_yes(h):
    """Placeholder: always bet up."""
    return "yes"


STRATEGIES = {"always_yes": always_yes}
