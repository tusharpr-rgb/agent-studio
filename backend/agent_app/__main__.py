import os
import sys

import uvicorn

from .server import create_app


def main():
    if not os.environ.get("AGENT_TOKEN"):
        sys.exit("AGENT_TOKEN is required; start the app through Agent Studio.")
    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ.get("AGENT_PORT", "8765")), log_level="warning")


if __name__ == "__main__":
    main()
