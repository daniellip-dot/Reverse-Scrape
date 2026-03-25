"""Regulatory data source definitions."""

REG_SOURCES = {
    "EA_WASTE": "Environment Agency Waste Permits",
    "EA_ENVPERM": "EA Environmental Permits",
    "CQC": "Care Quality Commission",
    "FCA": "Financial Conduct Authority",
    "ICO": "Information Commissioner's Office",
    "SIA": "Security Industry Authority",
}


def get_source(key):
    """Get regulatory source by key."""
    return REG_SOURCES.get(key, key)
