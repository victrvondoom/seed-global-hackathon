"""IATA Bar Coded Boarding Pass (BCBP, Resolution 792), mandatory items, single leg ("M1").

Every field has a fixed width; the builder pads/validates each one and asserts the 60-character total,
so a malformed pass is impossible to emit rather than merely unlikely. No conditional section is
written (field-size "00"), which the standard allows.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

FIELDS = (  # (name, width) in standard order
    ("format_code", 1), ("legs", 1), ("passenger_name", 20), ("eticket", 1), ("pnr", 7), ("from", 3), ("to", 3),
    ("carrier", 3), ("flight_number", 5), ("julian_date", 3), ("compartment", 1), ("seat", 4), ("sequence", 5),
    ("passenger_status", 1), ("conditional_size", 2),
)
MANDATORY_LEN = 60
SEAT_LETTERS = "ABCDEF"


class BCBPError(ValueError):
    pass


def bcbp_name(full_name: str) -> str:
    """'Elena María Vance' → 'VANCE/ELENA MARIA'. ASCII only, as printed on travel documents."""
    ascii_ = unicodedata.normalize("NFKD", full_name).encode("ascii", "ignore").decode()
    parts = [p for p in re.sub(r"[^A-Za-z ]", " ", ascii_).upper().split() if p]
    if not parts:
        raise BCBPError("Passenger name has no Latin letters")
    surname, given = parts[-1], " ".join(parts[:-1])
    return (f"{surname}/{given}" if given else surname)[:20]


def assign_seat(order_id: str, pax_index: int) -> tuple[str, int]:
    """Deterministic simulator seat and check-in sequence for this order/passenger."""
    h = int(hashlib.sha256(f"{order_id}:{pax_index}".encode()).hexdigest(), 16)
    row = 8 + (h % 22)
    letter = SEAT_LETTERS[(h // 22 + pax_index) % 6]
    return f"{row:03d}{letter}", 1 + (h // 997) % 180


@dataclass(frozen=True)
class BoardingPass:
    data: str
    fields: dict[str, str]
    seat: str
    sequence: int


def build(*, name: str, pnr: str, origin: str, destination: str, flight: str, day: date, seat: str,
          sequence: int, compartment: str = "Y", status: str = "1") -> BoardingPass:
    m = re.fullmatch(r"([A-Z0-9]{2,3})\s*(\d{1,4})([A-Z]?)", flight.strip().upper())
    if not m or not re.search(r"[A-Z]", m.group(1)):  # airline designators always contain a letter
        raise BCBPError(f"Unrecognised flight number {flight!r}")
    if not re.fullmatch(r"\d{3}[A-Z]", seat):
        raise BCBPError(f"Seat must look like 012A, got {seat!r}")
    if not (re.fullmatch(r"[A-Z]{3}", origin) and re.fullmatch(r"[A-Z]{3}", destination)):
        raise BCBPError("Airport codes must be 3 letters")
    if not re.fullmatch(r"[A-Z0-9]{5,7}", pnr):
        raise BCBPError(f"PNR must be 5–7 alphanumerics, got {pnr!r}")
    if not 1 <= sequence <= 9999:
        raise BCBPError("Check-in sequence out of range")
    values = {
        "format_code": "M", "legs": "1", "passenger_name": bcbp_name(name).ljust(20), "eticket": "E",
        "pnr": pnr.ljust(7), "from": origin, "to": destination, "carrier": m.group(1).ljust(3),
        "flight_number": (m.group(2).zfill(4) + m.group(3)).ljust(5), "julian_date": f"{day.timetuple().tm_yday:03d}",
        "compartment": compartment, "seat": seat, "sequence": f"{sequence:04d} ", "passenger_status": status,
        "conditional_size": "00",
    }
    for name_, width in FIELDS:
        if len(values[name_]) != width:
            raise BCBPError(f"{name_} must be {width} characters, got {values[name_]!r}")
    data = "".join(values[n] for n, _ in FIELDS)
    if len(data) != MANDATORY_LEN:
        raise BCBPError("BCBP mandatory section must be 60 characters")
    return BoardingPass(data=data, fields=values, seat=seat, sequence=sequence)


def parse(data: str) -> dict[str, str]:
    """Inverse of build() for the mandatory section — used by tests and to explain a scanned pass."""
    if len(data) < MANDATORY_LEN or data[:2] != "M1":
        raise BCBPError("Not a single-leg BCBP string")
    out, i = {}, 0
    for n, w in FIELDS:
        out[n] = data[i:i + w]
        i += w
    return out
