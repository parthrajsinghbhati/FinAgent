from finagent.catalog import search_catalog
from finagent.models import Issuer


def company(name, symbol, aliases=()):
    return Issuer(
        id=symbol.lower(), name=name, symbol=symbol, nse_symbol=symbol, aliases=list(aliases),
    )


CATALOG = [
    company("Infosys Limited", "INFY"),
    company("Tata Consultancy Services Limited", "TCS", ["Tata Consultancy"]),
    company("LTM Limited", "LTM", ["LTIMindtree", "LTIM"]),
    company("Tech Mahindra Limited", "TECHM"),
    company("HCL Technologies Limited", "HCLTECH", ["HCLTech"]),
]


def symbols(query):
    return [issuer.symbol for issuer in search_catalog(CATALOG, query, 8)]


def test_search_company_name_symbol_and_previous_name():
    assert symbols("tcs") == ["TCS"]
    assert symbols("Tata Consultancy") == ["TCS"]
    assert symbols("ltimindtree") == ["LTM"]
    assert symbols("mahindra") == ["TECHM"]
    assert symbols("HCL Tech") == ["HCLTECH"]


def test_search_suggestions_allow_typos_but_prefer_literal_matches():
    assert symbols("ics")[0] == "TCS"
    assert symbols("infsoys")[0] == "INFY"
    assert symbols("tech")[0] == "TECHM"
    assert symbols("zzzzzz") == []


def test_search_limit():
    assert len(search_catalog(CATALOG, "", 2)) == 2
