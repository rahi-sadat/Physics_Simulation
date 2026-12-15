# SPDX-License-Identifier: AGPL-3.0-only
"""LAN exposure is opt-in (phone camera hand-off). Default binding stays localhost."""

import os


def lan_enabled() -> bool:
    return os.environ.get("PHYSICS_LAN", "0") == "1"
