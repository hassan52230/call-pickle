"""Start the local dev server (a stand-in for the Make.com scenarios).

    python dev_server.py              # http://127.0.0.1:8000
    python dev_server.py --port 9000

To let Vapi reach it during a real phone call, expose it with a tunnel, e.g.
`ngrok http 8000`, then run: python scripts/create_assistant.py --dev-url https://<id>.ngrok.app
"""

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run("callpickle.server:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
