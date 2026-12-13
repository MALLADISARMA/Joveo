"""Deterministic title variants."""

TITLE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "data analyst": (
        "Business Data Analyst",
        "Reporting Analyst",
        "Data Reporting Analyst",
    ),
    "software engineer": (
        "Software Developer",
        "Software Programmer",
        "Application Developer",
    ),
    "data scientist": ("Machine Learning Scientist", "Data Science Analyst"),
    "product manager": ("Product Owner", "Digital Product Manager"),
}


def generate_title_variants(role: str, seniority: str | None = None) -> list[str]:
    role = " ".join(role.split()).strip()
    lower = role.casefold()
    variants = [role]
    for key, synonyms in TITLE_SYNONYMS.items():
        if key in lower:
            variants.extend(synonyms)
            break
    unique: list[str] = []
    for variant in variants:
        normalized = " ".join(variant.split())
        if normalized.casefold() not in {item.casefold() for item in unique}:
            unique.append(normalized)
    if seniority:
        seniority_lower = seniority.casefold()
        for variant in list(unique):
            if seniority_lower not in variant.casefold():
                if "senior" in seniority_lower or "lead" in seniority_lower:
                    unique.append(f"{seniority} {variant}")
    return unique[:6]
