import os
import sys
import threading

import uvicorn

from .server import create_app


def main():
    if not os.environ.get("AGENT_TOKEN"):
        sys.exit("AGENT_TOKEN is required; start the app through Agent Studio.")
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=int(os.environ.get("AGENT_PORT", "8765")),
                                           log_level="warning"))
    if os.environ.get("AGENT_WATCH_PARENT") and sys.stdin:
        def watch():
            # stdin reaches end of file when the window process is gone, however it ended
            try:
                while os.read(sys.stdin.fileno(), 1024):
                    pass
            except OSError:
                pass
            app.state.hub.shutdown_processes()
            os._exit(0)

        threading.Thread(target=watch, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
