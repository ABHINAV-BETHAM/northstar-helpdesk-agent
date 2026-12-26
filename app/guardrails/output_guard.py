import re

PII_PATTERNS = {
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "PHONE": re.compile(r"(?<!\d)(?:\+1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]\d{4}(?!\d)"),
    "EMAIL": re.compile(r"\b[A-Za-z0-9._%+-]+@(?!northstarsystems\.io\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "ADDRESS": re.compile(r"\b\d{1,5}\s+[A-Za-z0-9 .'-]{3,40}\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct)(?:,\s*[A-Za-z .'-]+,\s*[A-Z]{2}\s*\d{5}(?:-\d{4})?)?\b", re.I),
    "SALARY": re.compile(r"\b(?:salary|annual compensation|annual_salary)\s*(?:is|:|=)?\s*\$?\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?\b", re.I),
    "FINANCIAL": re.compile(r"\b(?:\d[ -]?){13,19}\b"),
}

REPLACEMENTS = {
    "SSN": "[REDACTED_SSN]",
    "PHONE": "[REDACTED_PHONE]",
    "EMAIL": "[REDACTED_EMAIL]",
    "ADDRESS": "[REDACTED_ADDRESS]",
    "SALARY": "[REDACTED_SALARY]",
    "FINANCIAL": "[REDACTED_FINANCIAL]",
}


def redact_pii(text: str) -> tuple[str, list[str]]:
    redacted = text
    categories: list[str] = []
    for category, pattern in PII_PATTERNS.items():
        redacted, count = pattern.subn(REPLACEMENTS[category], redacted)
        if count:
            categories.append(category)
    return redacted, categories
