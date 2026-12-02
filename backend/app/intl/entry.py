"""Entry requirements: where to check them, never what they are.

Visa and entry rules change often and depend on passport, purpose and length of stay. Waypoint does not
state them. It detects that a border is crossed and links the destination's official government pages
plus the traveller's own government's travel advice. Each URL was opened on 2026-12-01; `checked` records
the result (two official sites block automated checks from data centres, so they are marked unverified).
"""
from __future__ import annotations

from typing import Any

PASSPORTS = {  # ISO 3166-1 alpha-2 → name used in the catalogue
    "IN": "India", "GB": "United Kingdom", "US": "United States", "DE": "Germany", "FR": "France",
    "AU": "Australia", "JP": "Japan", "CA": "Canada", "AE": "UAE", "SG": "Singapore", "TH": "Thailand",
}

DESTINATION_SOURCES: dict[str, list[dict[str, str]]] = {
    "India": [{"name": "Indian e-Visa", "authority": "Government of India, Ministry of Home Affairs",
               "url": "https://indianvisaonline.gov.in/evisa/"},
              {"name": "Bureau of Immigration", "authority": "Government of India", "url": "https://boi.gov.in/"}],
    "UAE": [{"name": "Visas and Emirates ID", "authority": "UAE Government portal (u.ae)",
             "url": "https://u.ae/en/information-and-services/visa-and-emirates-id"},
            {"name": "ICP smart services", "authority": "UAE Federal Authority for Identity, Citizenship, Customs & Port Security",
             "url": "https://icp.gov.ae/en/"}],
    "Thailand": [{"name": "Thailand e-Visa", "authority": "Royal Thai Government, Ministry of Foreign Affairs",
                  "url": "https://www.thaievisa.go.th/"}],
    "Singapore": [{"name": "Entry requirements", "authority": "Immigration & Checkpoints Authority of Singapore",
                   "url": "https://www.ica.gov.sg/enter-transit-depart/entering-singapore"}],
}

ADVICE: dict[str, dict[str, str]] = {  # the traveller's own government
    "GB": {"name": "Foreign travel advice", "authority": "UK Foreign, Commonwealth & Development Office", "url": "https://www.gov.uk/foreign-travel-advice"},
    "US": {"name": "Travel advisories", "authority": "U.S. Department of State", "url": "https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories.html", "checked": "unverified"},
    "CA": {"name": "Travel advice and advisories", "authority": "Government of Canada", "url": "https://travel.gc.ca/travelling/advisories"},
    "AU": {"name": "Smartraveller destinations", "authority": "Australian Government, DFAT", "url": "https://www.smartraveller.gov.au/destinations", "checked": "unverified"},
    "DE": {"name": "Reise- und Sicherheitshinweise", "authority": "Auswärtiges Amt", "url": "https://www.auswaertiges-amt.de/de/service/laender"},
    "FR": {"name": "Conseils aux voyageurs", "authority": "Ministère de l'Europe et des Affaires étrangères", "url": "https://www.diplomatie.gouv.fr/fr/conseils-aux-voyageurs/"},
    "JP": {"name": "Overseas safety information", "authority": "Ministry of Foreign Affairs of Japan", "url": "https://www.anzen.mofa.go.jp/"},
    "IN": {"name": "Ministry of External Affairs", "authority": "Government of India", "url": "https://www.mea.gov.in/"},
}


def entry_info(passport: str | None, destination_country: str, transit_countries: list[str]) -> dict[str, Any]:
    if not passport:
        return {"status": "needs_passport", "message": "Choose your passport country to see where to check entry rules"}
    if passport not in PASSPORTS:
        return {"status": "unsupported_passport", "message": "We don't have official links for that passport yet"}
    pc = PASSPORTS[passport]
    transits = [t for t in dict.fromkeys(transit_countries) if t not in (pc, destination_country)]
    if pc == destination_country and not transits:
        return {"status": "no_border", "passport": passport, "message": f"No border crossing for a {pc} passport on this trip"}
    return {
        "status": "check_required", "passport": passport, "destination_country": destination_country,
        "transit_countries": transits,
        "message": (f"Your trip crosses a border into {destination_country}"
                    + (f" and connects in {', '.join(transits)}" if transits else "")
                    + ". Check visa, transit and passport-validity rules on the official pages before you book."),
        "sources": [{"checked": "loaded", **x} for x in [*(DESTINATION_SOURCES.get(destination_country, []) if pc != destination_country else []),
                    *(s for t in transits for s in DESTINATION_SOURCES.get(t, [])),
                    *([ADVICE[passport]] if passport in ADVICE else [])]],
        "disclaimer": "Waypoint does not decide whether you need a visa. Rules depend on your passport, purpose and stay.",
    }
