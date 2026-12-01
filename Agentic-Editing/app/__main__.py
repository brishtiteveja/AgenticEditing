"""Run the studio: python -m app  (serves http://127.0.0.1:4610, this Mac only)."""
import os

import uvicorn


def main() -> None:
    port = int(os.environ.get("STUDIO_PORT", "4610"))
    print(f"Agentic Studio on http://127.0.0.1:{port}")
    # Bound to 127.0.0.1 on purpose: the app serves files from this Mac and has no login.
    uvicorn.run("app.server:app", host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
