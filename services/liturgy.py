"""Liturgical season computation. Returns (season_name, accent_hex)."""
from datetime import date, timedelta


# Liturgical colors. Each entry is (display_name_en, accent_hex, display_name_ta).
# Note: the accent_hex is a UI hint, NOT the literal liturgical-vestment color.
# We need every color to read clearly against the cream brand-ivory background
# (#F5EFE0) — so "white" (Christmas/Easter) becomes champagne/burnished gold,
# which carries the same joy-and-glory connotation while staying visible.
SEASONS = {
    "advent":    ("Advent",          "#5A2A82", "திருவருகைக் காலம்"),
    "christmas": ("Christmas",       "#D9A33A", "கிறிஸ்துமஸ் காலம்"),  # warm gold (white+gold)
    "lent":      ("Lent",            "#5A2A82", "தவக் காலம்"),
    "triduum":   ("Sacred Triduum",  "#8B0000", "புனித மூன்று நாள்"),
    "easter":    ("Eastertide",      "#D9A33A", "பாஸ்கா காலம்"),       # was invisible #F5F0E1
    "pentecost": ("Pentecost",       "#C0392B", "பெந்தெகோஸ்தே"),
    "ordinary":  ("Ordinary Time",   "#2E7D32", "பொதுக் காலம்"),
}


def _easter(year):
    """Anonymous Gregorian / Computus."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    L = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * L) // 451
    month = (h + L - 7 * m + 114) // 31
    day = ((h + L - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _first_sunday_of_advent(year):
    christmas = date(year, 12, 25)
    weekday = christmas.weekday()  # Mon=0..Sun=6
    days_back_to_sunday = (weekday + 1) % 7
    fourth_sunday = christmas - timedelta(days=days_back_to_sunday)
    return fourth_sunday - timedelta(weeks=3)


def current_season(d):
    """Return (display_name_en, accent_hex, display_name_ta) for the given date."""
    year = d.year
    advent_start = _first_sunday_of_advent(year)
    christmas = date(year, 12, 25)
    baptism_of_lord = _baptism_of_lord(year)
    easter = _easter(year)
    ash_wednesday = easter - timedelta(days=46)
    holy_thursday = easter - timedelta(days=3)
    pentecost = easter + timedelta(days=49)

    if d >= advent_start:
        return SEASONS["advent"]
    if d >= date(year, 12, 25) or (date(year, 1, 1) <= d <= baptism_of_lord):
        return SEASONS["christmas"]
    if holy_thursday <= d < easter + timedelta(days=1):
        return SEASONS["triduum"]
    if ash_wednesday <= d < holy_thursday:
        return SEASONS["lent"]
    if easter <= d < pentecost:
        return SEASONS["easter"]
    if d == pentecost:
        return SEASONS["pentecost"]
    return SEASONS["ordinary"]


def _baptism_of_lord(year):
    """Sunday after Epiphany (Jan 6) — simple approximation."""
    epiphany = date(year, 1, 6)
    weekday = epiphany.weekday()
    days_to_sunday = (6 - weekday) % 7 or 7
    return epiphany + timedelta(days=days_to_sunday)
