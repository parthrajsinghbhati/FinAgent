"""Rank company name, symbol, alias and close spelling matches."""

import re
from difflib import SequenceMatcher

from finagent.models import Issuer

BROWSE_SYMBOLS = (
    "INFY", "TCS", "RELIANCE", "HDFCBANK", "ICICIBANK", "WIPRO",
    "BHARTIARTL", "SBIN", "BAJFINANCE", "HCLTECH", "LT", "HINDUNILVR",
)


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def search_catalog(issuers: list[Issuer], query: str, limit: int) -> list[Issuer]:
    search = normalize(query)
    if not search:
        if query.strip():
            return []
        ranks = {symbol: i for i, symbol in enumerate(BROWSE_SYMBOLS)}
        return sorted(issuers, key=lambda issuer: (
            ranks.get(issuer.nse_symbol, len(ranks)), issuer.name.casefold(),
        ))[:limit]

    direct = []
    terms_by_issuer = []
    for issuer in issuers:
        symbols = {normalize(issuer.symbol), normalize(issuer.nse_symbol)}
        names = {normalize(name) for name in [issuer.name, *issuer.aliases]}

        if search in symbols:
            direct.append((0, issuer))
        elif search in names:
            direct.append((1, issuer))
        elif any(term.startswith(search) for term in symbols):
            direct.append((2, issuer))
        elif any(term.startswith(search) for term in names):
            direct.append((3, issuer))
        elif any(search in term for term in symbols | names):
            direct.append((4, issuer))
        terms_by_issuer.append((issuer, symbols, names))

    # Edit-distance suggestions are a fallback. Literal queries can return
    # immediately without scoring hundreds of unrelated company names.
    matches = direct
    if not direct and len(search) >= 3:
        for issuer, symbols, names in terms_by_issuer:
            symbol_score = max(SequenceMatcher(None, search, symbol).ratio() for symbol in symbols)
            name_tokens = re.findall(r"[a-z0-9]+", issuer.name.casefold())
            candidates = names | {token for token in name_tokens if token not in {"limited", "ltd"}}
            name_score = max(SequenceMatcher(None, search, token).ratio() for token in candidates)
            if name_score >= 0.78 or symbol_score >= (2 / 3 if len(search) == 3 else 0.78):
                matches.append((-max(symbol_score, name_score), issuer))

    return [
        issuer for _, issuer in sorted(matches, key=lambda item: (item[0], item[1].name.casefold()))[:limit]
    ]
