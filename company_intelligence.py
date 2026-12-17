"""Optional company intelligence sourced from official SEC EDGAR data.

Only US SEC filers can be enriched. No estimates are fabricated; unavailable
fields are omitted. Configure SEC_USER_AGENT with a real contact email.
"""
import logging
import os
import re
from functools import lru_cache

import requests

LOG = logging.getLogger(__name__)
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SEC_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
TIMEOUT = (10, 30)
MAX_COMPANIES_PER_RUN = 3

REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
)
NET_INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss")
ASSET_TAGS = ("Assets",)
LIABILITY_TAGS = ("Liabilities",)
DEBT_TAGS = (
    "LongTermDebtAndFinanceLeaseObligations",
    "LongTermDebt",
    "LongTermDebtNoncurrent",
)


def _headers(user_agent):
    return {"User-Agent": user_agent, "Accept": "application/json"}


def _get_json(url, user_agent):
    response = requests.get(url, headers=_headers(user_agent), timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


@lru_cache(maxsize=1)
def _load_ticker_map(user_agent):
    payload = _get_json(SEC_TICKERS_URL, user_agent)
    rows = payload if isinstance(payload, list) else payload.values()
    companies = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name", "")).strip()
        ticker = str(row.get("ticker", "")).strip().upper()
        cik = row.get("cik")
        if name and ticker and cik:
            companies.append({
                "name": name,
                "ticker": ticker,
                "cik": str(cik).zfill(10),
                "exchange": str(row.get("exchange", "")).strip(),
            })
    return companies


def _find_companies(text, companies):
    text = str(text or "").casefold()
    matches = []
    legal_suffixes = re.compile(
        r"\b(incorporated|inc|corporation|corp|company|co|limited|ltd|plc|llc|lp)\b",
        re.I
    )
    for company in companies:
        name = company["name"]
        short_name = legal_suffixes.sub("", name).strip(" ,.-")
        aliases = {name, short_name}
        # Match legal and shortened issuer names, but never bare ticker symbols.
        matched = any(
            len(alias) >= 4
            and re.search(
                r"(?<!\w)" + re.escape(alias.casefold()) + r"(?!\w)",
                text
            )
            for alias in aliases
        )
        if matched:
            matches.append(company)
    matches.sort(key=lambda item: len(item["name"]), reverse=True)
    unique = []
    seen = set()
    for item in matches:
        if item["cik"] not in seen:
            unique.append(item)
            seen.add(item["cik"])
    return unique


def _latest_fact(facts, tags, duration_required=True):
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    candidates = []
    for tag in tags:
        concept = us_gaap.get(tag)
        if not isinstance(concept, dict):
            continue
        for unit, rows in concept.get("units", {}).items():
            if unit not in ("USD", "shares", "USD/shares"):
                continue
            for row in rows:
                form = row.get("form")
                if form not in ("10-K", "10-Q", "20-F", "40-F"):
                    continue
                if not row.get("end") or row.get("val") is None:
                    continue
                if duration_required and not row.get("start"):
                    continue
                start = row.get("start")
                duration = None
                if start:
                    try:
                        from datetime import date
                        duration = (date.fromisoformat(row["end"]) - date.fromisoformat(start)).days
                    except ValueError:
                        continue
                # Revenue/net income/debt flow candidates must be annual or quarterly durations.
                if duration is not None and not (45 <= duration <= 400):
                    continue
                candidates.append((row.get("end", ""), row.get("filed", ""), tag, unit, row))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    end, filed, tag, unit, row = candidates[0]
    return {
        "value": row["val"],
        "unit": unit,
        "period_end": end,
        "filed": filed,
        "form": row.get("form"),
        "tag": tag,
    }


def _format_money(fact):
    if not fact:
        return None
    value = fact["value"]
    if fact["unit"] != "USD":
        return None
    return {
        "value": value,
        "display": f"USD {value:,.0f}",
        "period_end": fact["period_end"],
        "filed": fact["filed"],
        "form": fact["form"],
        "source_tag": fact["tag"],
    }


def _extract_profile(company, user_agent):
    cik = company["cik"]
    submissions = _get_json(SEC_SUBMISSIONS_URL.format(cik=cik), user_agent)
    facts = _get_json(SEC_FACTS_URL.format(cik=cik), user_agent)
    addresses = submissions.get("addresses", {})
    business = addresses.get("business", {}) if isinstance(addresses, dict) else {}
    hq_parts = [
        business.get("city"), business.get("stateOrCountry"),
        business.get("zipCode"), business.get("country")
    ]
    headquarters = ", ".join(str(part) for part in hq_parts if part)

    metrics = {}
    for key, tags in (
        ("revenue", REVENUE_TAGS),
        ("net_income", NET_INCOME_TAGS),
        ("total_assets", ASSET_TAGS),
        ("total_liabilities", LIABILITY_TAGS),
        ("long_term_debt", DEBT_TAGS),
    ):
        metric = _format_money(_latest_fact(facts, tags, duration_required=(key in ("revenue", "net_income"))))
        if metric:
            metrics[key] = metric

    profile = {
        "name": submissions.get("name") or company["name"],
        "ticker": company["ticker"],
        "exchange": company.get("exchange") or "",
        "industry": submissions.get("sicDescription") or "",
        "headquarters": headquarters,
        "cik": cik,
        "metrics": metrics,
        "source_name": "U.S. Securities and Exchange Commission (SEC)",
        "source_url": f"https://www.sec.gov/edgar/browse/?CIK={int(cik)}&owner=exclude",
        "facts_url": SEC_FACTS_URL.format(cik=cik),
        "filing_url": f"https://www.sec.gov/edgar/browse/?CIK={int(cik)}",
    }
    return profile


def enrich_stories(stories):
    """Attach official SEC profiles to stories with clear company-name matches."""
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent:
        LOG.info("SEC company intelligence skipped: SEC_USER_AGENT with contact email is not configured.")
        return stories

    try:
        companies = _load_ticker_map(user_agent)
    except Exception as exc:
        LOG.warning("SEC ticker directory unavailable: %s", exc)
        return stories

    selected = {}
    story_matches = {}
    for story in stories or []:
        text = f"{story.get('headline', '')} {story.get('summary', '')}"
        matches = _find_companies(text, companies)
        if matches:
            chosen = matches[:2]
            story_matches[story.get("article_id")] = chosen
            for company in chosen:
                selected[company["cik"]] = company

    profiles = {}
    for company in list(selected.values())[:MAX_COMPANIES_PER_RUN]:
        try:
            profiles[company["cik"]] = _extract_profile(company, user_agent)
        except Exception as exc:
            LOG.warning("SEC profile lookup failed for %s: %s", company["name"], exc)

    for story in stories or []:
        attached = []
        for company in story_matches.get(story.get("article_id"), []):
            profile = profiles.get(company["cik"])
            if profile:
                attached.append(profile)
        story["company_intelligence"] = attached
    return stories
