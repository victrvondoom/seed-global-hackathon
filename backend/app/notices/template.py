"""Locked traveller-notice template. An agent (LLM or script) may fill typed fields and one advisory slot;
it can never change the layout, add markup, link off-domain, add a second call to action, or state a
price the backend did not compute. check() decides before render(); render() only accepts checked fills.

Error codes (stable, for agents and tests):
  template/value        a typed field is missing or out of range
  template/slot-element a block type other than heading/text/button/link
  template/slot-count   more than one heading, not exactly one button, or too many blocks
  template/link-domain  a button/link pointing anywhere but the configured app host
  template/link-text    vague link text ("click here", "here", "link", …)
  template/markup       HTML, markdown links or bare URLs inside text
  template/price        a money amount that is not one of the facts' amounts
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError


class _Block(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Heading(_Block):
    type: Literal["heading"]
    text: str = Field(min_length=1, max_length=80)


class Text(_Block):
    type: Literal["text"]
    text: str = Field(min_length=1, max_length=600)


class Button(_Block):
    type: Literal["button"]
    text: str = Field(min_length=2, max_length=40)
    href: str = Field(max_length=300)


class Link(_Block):
    type: Literal["link"]
    text: str = Field(min_length=2, max_length=60)
    href: str = Field(max_length=300)


Block = Annotated[Heading | Text | Button | Link, Field(discriminator="type")]


class NoticeFill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["delay", "cancellation", "schedule_change"]
    flight: str = Field(pattern=r"^[A-Z0-9]{2,3} \d{1,4}$")
    new_time: str | None = Field(default=None, pattern=r"^[0-2]\d:[0-5]\d$")
    delay_min: int | None = Field(default=None, ge=5, le=720)
    preview: str = Field(min_length=10, max_length=140)
    slot: list[dict[str, Any]] = Field(max_length=8)


VAGUE = {"click here", "here", "link", "this link", "read more", "more", "click", "tap here"}
MARKUP = re.compile(r"<[a-zA-Z/!]|\[[^\]]*\]\([^)]*\)|https?://|www\.", re.I)
MONEY = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
_blocks = TypeAdapter(list[Block])


@dataclass(frozen=True)
class Facts:
    """What the backend knows. Only these amounts may appear in agent text."""
    trip_url: str
    allowed_hosts: tuple[str, ...]
    amounts_minor: frozenset[int]


def _err(code: str, path: str, message: str) -> dict[str, str]:
    return {"code": code, "path": path, "message": message}


def check(raw: dict[str, Any], facts: Facts) -> tuple[list[dict[str, str]], NoticeFill | None, list[Any]]:
    errors: list[dict[str, str]] = []
    try:
        fill = NoticeFill.model_validate(raw)
    except ValidationError as e:
        return [_err("template/value", ".".join(map(str, x["loc"])), x["msg"]) for x in e.errors()], None, []
    if fill.kind == "delay" and (fill.delay_min is None or fill.new_time is None):
        errors.append(_err("template/value", "delay_min", "A delay notice needs delay_min and new_time"))
    blocks: list[Any] = []
    for i, b in enumerate(fill.slot):
        if b.get("type") not in ("heading", "text", "button", "link"):
            errors.append(_err("template/slot-element", f"slot.{i}", f"{b.get('type')!r} is not allowed; use heading, text, button or link"))
            continue
        try:
            blocks.append(_blocks.validate_python([b])[0])
        except ValidationError as e:
            errors += [_err("template/value", f"slot.{i}." + ".".join(map(str, x["loc"][2:])), x["msg"]) for x in e.errors()]
    kinds = [b.type for b in blocks]
    if kinds.count("heading") > 1:
        errors.append(_err("template/slot-count", "slot", "At most one heading"))
    if kinds.count("button") != 1:
        errors.append(_err("template/slot-count", "slot", "Exactly one button: every notice has one next step"))
    for path, txt in [("preview", fill.preview), *((f"slot.{i}", b.text) for i, b in enumerate(blocks))]:
        if MARKUP.search(txt):
            errors.append(_err("template/markup", path, "No HTML, markdown links or URLs in text"))
        for m in MONEY.finditer(txt):
            minor = round(float(m.group(1).replace(",", "")) * 100)
            if minor not in facts.amounts_minor:
                errors.append(_err("template/price", path, f"₹{m.group(1)} is not a price Waypoint computed"))
    for i, b in enumerate(blocks):
        if isinstance(b, (Button, Link)):
            u = urlparse(b.href)
            if u.scheme not in ("https", "http") or (u.hostname or "") not in facts.allowed_hosts:
                errors.append(_err("template/link-domain", f"slot.{i}.href", f"Links may only go to {', '.join(facts.allowed_hosts)}"))
            if b.text.strip().lower().rstrip(".!") in VAGUE:
                errors.append(_err("template/link-text", f"slot.{i}.text", "Say where the link goes, not 'click here'"))
    return errors, (fill if not errors else None), blocks


BRAND = {"ink": "#0b1650", "orange": "#f36b21", "paper": "#fff8f1", "muted": "#4a5378"}
TITLE = {"delay": "Your flight is delayed", "cancellation": "Your flight is cancelled", "schedule_change": "Your schedule changed"}


def render(fill: NoticeFill, blocks: list[Any]) -> tuple[str, str]:
    """Locked chrome; every agent string is HTML-escaped. Table layout so classic email clients render it."""
    e = html.escape
    banner = f"{fill.flight} · {TITLE[fill.kind]}" + (f" · +{fill.delay_min} min · now {fill.new_time}" if fill.delay_min else "")
    body, text = [], [f"WAYPOINT — {banner}", ""]
    for b in blocks:
        if isinstance(b, Heading):
            body.append(f'<tr><td style="padding:0 28px 8px;font:600 20px Arial,sans-serif;color:{BRAND["ink"]}">{e(b.text)}</td></tr>')
            text += [b.text.upper(), ""]
        elif isinstance(b, Text):
            body.append(f'<tr><td style="padding:0 28px 14px;font:15px/1.5 Arial,sans-serif;color:{BRAND["muted"]}">{e(b.text)}</td></tr>')
            text += [b.text, ""]
        elif isinstance(b, Button):
            body.append(f'<tr><td style="padding:6px 28px 20px"><a href="{e(b.href, quote=True)}" style="display:inline-block;background:{BRAND["orange"]};'
                        f'color:{BRAND["ink"]};font:700 15px Arial,sans-serif;text-decoration:none;padding:12px 22px;border-radius:8px">{e(b.text)}</a></td></tr>')
            text += [f"{b.text}: {b.href}", ""]
        else:
            body.append(f'<tr><td style="padding:0 28px 12px;font:14px Arial,sans-serif"><a href="{e(b.href, quote=True)}" style="color:#b84a0e">{e(b.text)}</a></td></tr>')
            text += [f"{b.text}: {b.href}", ""]
    doc = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
           f'<title>{e(banner)}</title></head><body style="margin:0;background:{BRAND["paper"]}">'
           f'<div style="display:none;max-height:0;overflow:hidden">{e(fill.preview)}</div>'
           f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:20px 10px">'
           f'<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#fff;border-radius:12px">'
           f'<tr><td style="padding:18px 28px;background:{BRAND["ink"]};color:#fff;font:700 20px Arial,sans-serif;border-radius:12px 12px 0 0">WAYPOINT<span style="color:{BRAND["orange"]}">.</span></td></tr>'
           f'<tr><td style="padding:14px 28px;background:{BRAND["orange"]};color:{BRAND["ink"]};font:700 16px Arial,sans-serif">{e(banner)}</td></tr>'
           f'<tr><td style="height:18px"></td></tr>{"".join(body)}'
           f'<tr><td style="padding:16px 28px;border-top:1px solid #e7e2ee;font:12px Arial,sans-serif;color:{BRAND["muted"]}">'
           f'Prices and bookings change only after you approve them in Waypoint. This notice was checked against a locked template.</td></tr>'
           f'</table></td></tr></table></body></html>')
    text += ["—", "Prices and bookings change only after you approve them in Waypoint."]
    return doc, "\n".join(text)
