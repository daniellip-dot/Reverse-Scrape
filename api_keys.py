"""API key management for Companies House and other services."""
import os
from itertools import cycle
from threading import Lock
from collections import defaultdict

# Global state for round-robin key rotation (legacy fallback)
_key_rotation_state = None
_rotation_lock = Lock()

# ── Load balancing state ────────────────────────────────────────────────────
# Tracks active requests per key for intelligent distribution
_key_stats = defaultdict(lambda: {"active": 0, "total": 0, "failures": 0})
_stats_lock = Lock()
_failed_keys = set()  # Track temporarily failed keys


def _get_available_keys():
    """Get list of available API keys from environment variables (CH_API_KEY_5, CH_API_KEY_6, etc.)."""
    available_keys = []

    # Check for CH_API_KEY_* pattern from environment variables
    # Note: check both CH_API_KEY_1 (numbered) and CH_API_KEY (legacy unnumbered) for i=1
    seen_values = set()
    for i in range(1, 20):  # Check up to 20 possible keys
        env_var = f"CH_API_KEY_{i}"
        val = os.environ.get(env_var)
        if val and val not in seen_values:
            available_keys.append(env_var)
            seen_values.add(val)
    # Legacy unnumbered key (CH_API_KEY without suffix)
    legacy_val = os.environ.get("CH_API_KEY")
    if legacy_val and legacy_val not in seen_values:
        available_keys.insert(0, "CH_API_KEY")
        seen_values.add(legacy_val)

    # Also check legacy COMPANIES_HOUSE_API_KEY pattern
    if os.environ.get("COMPANIES_HOUSE_API_KEY") and "COMPANIES_HOUSE_API_KEY" not in available_keys:
        available_keys.append("COMPANIES_HOUSE_API_KEY")

    return available_keys


def _init_rotation():
    """Initialize the key rotation cycle."""
    global _key_rotation_state
    available_keys = _get_available_keys()
    if available_keys:
        _key_rotation_state = cycle(available_keys)
        return True
    return False


def get_least_loaded_key():
    """Get the API key with fewest active requests (load balancing)."""
    available_keys = _get_available_keys()
    if not available_keys:
        return ""

    with _stats_lock:
        # Filter out failed keys temporarily
        healthy_keys = [k for k in available_keys if k not in _failed_keys]
        if not healthy_keys:
            # All keys failed, reset and try again
            _failed_keys.clear()
            healthy_keys = available_keys

        # Return key with lowest active request count
        best_key = min(healthy_keys, key=lambda k: _key_stats[k]["active"])
        key_value = os.environ.get(best_key, "")
        return key_value


def get_rotated_key():
    """Get next API key in rotation (thread-safe round-robin)."""
    global _key_rotation_state

    with _rotation_lock:
        if _key_rotation_state is None:
            if not _init_rotation():
                return ""  # No keys available

        # Get next key name from the rotation cycle
        key_name = next(_key_rotation_state)
        key_value = os.environ.get(key_name, "")
        return key_value


def get_balanced_key():
    """Get API key using load balancing (prefer least-loaded key)."""
    # Try load-balanced approach first
    key = get_least_loaded_key()
    if key:
        return key

    # Fallback to round-robin if load balancing fails
    return get_rotated_key()


def track_request_start(key):
    """Track that a request has started using this key."""
    with _stats_lock:
        _key_stats[key]["active"] += 1
        _key_stats[key]["total"] += 1


def track_request_end(key, success=True):
    """Track that a request has completed. Mark key as failed if unsuccessful."""
    with _stats_lock:
        _key_stats[key]["active"] = max(0, _key_stats[key]["active"] - 1)
        if not success:
            _key_stats[key]["failures"] += 1
            if _key_stats[key]["failures"] >= 3:  # Mark key as failed after 3 failures
                _failed_keys.add(key)


def get_key_stats():
    """Get performance stats for all keys."""
    with _stats_lock:
        return dict(_key_stats)


def reset_key_stats():
    """Reset all key statistics."""
    with _stats_lock:
        _key_stats.clear()
        _failed_keys.clear()


def get_auth():
    """Return (username, password) tuple for Companies House API auth with load balancing."""
    # Use load-balanced key selection (prefers least-loaded key)
    key = get_balanced_key()
    if key:
        return (key, "")

    # Fallback to legacy single key
    key = os.environ.get("COMPANIES_HOUSE_API_KEY", "")
    return (key, "")


def get_key(name="COMPANIES_HOUSE_API_KEY"):
    """Get a specific API key by environment variable name."""
    return os.environ.get(name, "")


def init():
    """Initialize API keys from .ch_api_key file if present."""
    if os.path.exists(".ch_api_key"):
        with open(".ch_api_key") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    key, val = line.split("=", 1)
                    os.environ[key.strip()] = val.strip()

    # Initialize the rotation cycle
    _init_rotation()


def key_count():
    """Count available Companies House API keys."""
    return len(_get_available_keys())
