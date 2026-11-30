"""Zero-key safe launcher for the Kaarya.ai LiveKit Voice Agent.

In Docker Compose without API keys, idles cleanly with a clear diagnostic message
instead of crash-looping. When LiveKit + Sarvam keys are present, launches agent/main.py.
"""
from __future__ import annotations

import logging
import subprocess
import sys
import time

from backend.config import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("kaarya.agent.runner")


def main() -> int:
    settings = get_settings()
    missing = [
        k
        for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "SARVAM_API_KEY")
        if k in settings.missing_voice_keys()
    ]
    if missing:
        logger.warning(
            "Voice Agent standing by (Demo / Zero-Key Mode): missing %s. "
            "Set these variables in .env to enable real-time LiveKit WebRTC voice.",
            ", ".join(missing),
        )
        try:
            while True:
                time.sleep(60)
        except KeyboardInterrupt:
            return 0

    mode = sys.argv[1] if len(sys.argv) > 1 else "start"
    logger.info("Starting LiveKit Voice Agent worker (%s mode)...", mode)
    return subprocess.call([sys.executable, "-m", "agent.main", mode])


if __name__ == "__main__":
    raise SystemExit(main())
