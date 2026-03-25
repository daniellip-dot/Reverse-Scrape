"""
intelligent_discovery.py — LLM-assisted discovery for novel sector searches

When a user searches for a sector not in the curated list (e.g., "insurance brokers",
"fintech compliance", "sustainable packaging"), this module:

1. Uses Claude to analyze the search query
2. Identifies relevant UK regulatory bodies (FCA, EA, CQC, SIA, ICO, etc.)
3. Identifies best-matching SIC codes
4. Suggests search filters and parameters
5. Returns a complete config ready for the pipeline

This handles novel/custom searches intelligently without manual curation.
"""

import os
import json
from anthropic import Anthropic

# Known UK regulatory bodies and their coverage
REGULATORY_BODIES = {
    "FCA": {
        "name": "Financial Conduct Authority",
        "coverage": ["insurance", "banking", "financial services", "investment", "pension", "fund management"],
        "registry_type": "licensed firms",
    },
    "EA_WASTE": {
        "name": "Environment Agency Waste Permits",
        "coverage": ["waste", "recycling", "landfill", "environmental", "hazardous"],
        "registry_type": "permitted operators",
    },
    "EA_ENVPERM": {
        "name": "EA Environmental Permits",
        "coverage": ["industrial", "environmental", "pollution", "emissions", "discharge"],
        "registry_type": "permitted installations",
    },
    "CQC": {
        "name": "Care Quality Commission",
        "coverage": ["healthcare", "care", "nursing", "medical", "social care", "hospital"],
        "registry_type": "regulated providers",
    },
    "SIA": {
        "name": "Security Industry Authority",
        "coverage": ["security", "guarding", "surveillance", "cctv", "alarm", "protection"],
        "registry_type": "licensed operatives",
    },
    "ICO": {
        "name": "Information Commissioner's Office",
        "coverage": ["data protection", "gdpr", "privacy", "information governance"],
        "registry_type": "registered processors",
    },
}

# Common SIC code ranges for reference
SIC_CATEGORIES = {
    "01-03": "Agriculture, forestry, fishing",
    "05-09": "Mining & quarrying",
    "10-33": "Manufacturing",
    "35-39": "Utilities & waste",
    "41-43": "Construction",
    "45-47": "Wholesale & retail",
    "49-53": "Transport & storage",
    "55-56": "Accommodation & food",
    "58-63": "Information & communication",
    "64-66": "Financial & insurance",
    "68-75": "Professional & technical services",
    "77-82": "Administrative & support services",
    "84-88": "Public admin & defense, health, education",
    "90-93": "Arts, entertainment, recreation",
    "94-99": "Other services",
}


def analyze_search_query(search_query: str, api_key: str = None) -> dict:
    """
    Use Claude to intelligently analyze a novel search query and suggest:
    - Regulatory bodies to check
    - SIC code ranges to target
    - Search parameters and filters

    Args:
        search_query: User's natural language search (e.g., "insurance brokers in London")
        api_key: Anthropic API key (uses env var if not provided)

    Returns:
        dict with keys:
            - sector_name: Identified sector
            - regulatory_bodies: List of relevant regulatory bodies
            - sic_codes: List of relevant SIC codes
            - location: Extracted location (if any)
            - filters: Suggested filters (size, profitability, etc.)
            - confidence: Confidence score (0-100)
            - reasoning: Explanation of the analysis
    """

    if api_key is None:
        api_key = os.environ.get("ANTHROPIC_API_KEY")

    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not found in environment. Please set it.")

    client = Anthropic(api_key=api_key)

    # Build system prompt with available resources
    regulatory_info = json.dumps(REGULATORY_BODIES, indent=2)

    system_prompt = f"""You are an expert in UK business registration and regulatory frameworks.

Your task is to analyze novel sector searches and identify:
1. The most relevant UK regulatory bodies to check for company registers
2. The most relevant SIC codes to search
3. Useful filters and parameters

AVAILABLE REGULATORY BODIES:
{regulatory_info}

SIC CODE CATEGORIES:
{json.dumps(SIC_CATEGORIES, indent=2)}

Respond in JSON format with these exact fields:
{{
    "sector_name": "clear name of the sector",
    "regulatory_bodies": ["FCA", "EA_WASTE", "CQC", "SIA", "ICO"] (list of most relevant),
    "sic_codes": ["65110", "66220", "74909"] (list of relevant 5-digit SIC codes),
    "location": "extracted location or null",
    "filters": {{"size": "small/medium/large", "profitability": "yes/no/unknown", "other": "notes"}},
    "confidence": 85 (0-100 scale),
    "reasoning": "brief explanation of why these bodies/codes were chosen"
}}"""

    response = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=500,
        system=system_prompt,
        messages=[
            {
                "role": "user",
                "content": f"Analyze this search query and suggest regulatory bodies and SIC codes:\n\n{search_query}"
            }
        ]
    )

    response_text = response.content[0].text

    # Extract JSON from response
    try:
        # Try to parse as direct JSON first
        result = json.loads(response_text)
    except json.JSONDecodeError:
        # Try to extract JSON from markdown code blocks
        if "```json" in response_text:
            json_str = response_text.split("```json")[1].split("```")[0].strip()
        elif "```" in response_text:
            json_str = response_text.split("```")[1].split("```")[0].strip()
        else:
            json_str = response_text
        result = json.loads(json_str)

    return result


def build_config_from_analysis(analysis: dict) -> dict:
    """
    Convert Claude's analysis into a pipeline-ready configuration.

    Args:
        analysis: Dict from analyze_search_query()

    Returns:
        Config object with sector, sic_codes, location, regulatory_bodies, etc.
    """

    config = {
        "sector": analysis.get("sector_name", "custom"),
        "sic_codes": analysis.get("sic_codes", []),
        "location": analysis.get("location"),
        "regulatory_bodies": analysis.get("regulatory_bodies", []),
        "filters": analysis.get("filters", {}),
        "discovery_method": "intelligent_discovery",
        "confidence": analysis.get("confidence", 0),
        "reasoning": analysis.get("reasoning", ""),
    }

    return config


def discover_for_novel_search(search_query: str, api_key: str = None) -> dict:
    """
    End-to-end discovery for a novel search query.

    1. Analyzes the query with Claude
    2. Identifies regulatory bodies and SIC codes
    3. Returns pipeline-ready config

    Args:
        search_query: User's natural language search
        api_key: Anthropic API key (uses env var if not provided)

    Returns:
        Pipeline config dict
    """

    print(f"\n🤖 Intelligent discovery for: '{search_query}'")

    # Step 1: Analyze with Claude
    print("  Analyzing search query with Claude...")
    analysis = analyze_search_query(search_query, api_key=api_key)

    print(f"  ✓ Sector identified: {analysis.get('sector_name')}")
    print(f"  ✓ Regulatory bodies: {', '.join(analysis.get('regulatory_bodies', []))}")
    print(f"  ✓ SIC codes: {', '.join(analysis.get('sic_codes', []))}")
    print(f"  ✓ Confidence: {analysis.get('confidence')}%")

    # Step 2: Build config
    config = build_config_from_analysis(analysis)

    return config


if __name__ == "__main__":
    # Test the intelligent discovery
    test_queries = [
        "Find insurance brokers in London",
        "I'm looking for fintech compliance companies",
        "Show me sustainable packaging manufacturers in the Midlands",
        "Find architecture and design firms that specialize in healthcare",
    ]

    for query in test_queries:
        try:
            config = discover_for_novel_search(query)
            print(f"\n  Config: {json.dumps(config, indent=2)}\n")
        except Exception as e:
            print(f"  ❌ Error: {e}\n")
