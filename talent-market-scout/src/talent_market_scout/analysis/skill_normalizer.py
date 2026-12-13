"""Conservative skill alias normalization."""

import re

ALIASES: dict[str, str] = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "js": "JavaScript",
    "java script": "JavaScript",
    "javascript": "JavaScript",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "reactjs": "React",
    "react js": "React",
    "react": "React",
    "nodejs": "Node.js",
    "node js": "Node.js",
    "node.js": "Node.js",
    "pytorch": "PyTorch",
    "python": "Python",
    "sql": "SQL",
    "aws": "AWS",
    "gcp": "Google Cloud Platform",
    "google cloud": "Google Cloud Platform",
    "google cloud platform": "Google Cloud Platform",
    "typescript": "TypeScript",
    "docker": "Docker",
    "terraform": "Terraform",
    "java": "Java",
}


def _key(value: str) -> str:
    value = value.strip().casefold()
    value = re.sub(r"\s+", " ", value)
    return value


def normalize_skill(value: str) -> str:
    """Canonicalize known aliases and retain unknown names without guessing."""
    normalized = re.sub(r"\s+", " ", value.strip())
    if not normalized:
        return ""
    key = _key(normalized)
    if key == "node":
        return "Node"
    if key in ALIASES:
        return ALIASES[key]
    return normalized


def evidence_names_skill(name: str, evidence: str) -> bool:
    canonical = normalize_skill(name).casefold()
    quoted = evidence.casefold()
    aliases = [
        alias for alias, target in ALIASES.items() if target.casefold() == canonical
    ]
    return canonical in quoted or any(alias in quoted for alias in aliases)
