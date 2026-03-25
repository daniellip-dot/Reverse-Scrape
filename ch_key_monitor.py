"""Monitor Companies House API key usage and performance."""
import time
from api_keys import get_key_stats, reset_key_stats, _get_available_keys
import os


def format_stats():
    """Return formatted statistics about API key usage."""
    stats = get_key_stats()
    available_keys = _get_available_keys()

    if not stats:
        return "No key statistics available yet"

    output = "\n📊 Companies House API Key Performance:\n"
    output += "=" * 70 + "\n"

    total_requests = 0
    total_failures = 0

    for key_env in available_keys:
        key_val = os.environ.get(key_env, "")[:8] + "..."
        if key_env in stats:
            s = stats[key_env]
            total_requests += s.get("total", 0)
            total_failures += s.get("failures", 0)
            active = s.get("active", 0)
            total = s.get("total", 0)
            failures = s.get("failures", 0)

            status = "🟢 Healthy" if failures < 3 else "🔴 Failed"
            output += f"  {key_env}: {status}\n"
            output += f"    Total requests: {total}\n"
            output += f"    Currently active: {active}\n"
            output += f"    Failures: {failures}\n"
            output += f"    Key: {key_val}\n"

    output += "=" * 70 + "\n"
    output += f"Overall: {total_requests} requests, {total_failures} failures\n"

    return output


def print_stats():
    """Print API key usage statistics."""
    print(format_stats())


def reset_stats():
    """Reset all API key statistics."""
    reset_key_stats()
    print("✅ API key statistics reset")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "reset":
        reset_stats()
    else:
        print_stats()
