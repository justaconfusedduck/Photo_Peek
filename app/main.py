import argparse
import asyncio

import uvicorn

from app import admin, client, db

CLIENT_PORT = 8000
ADMIN_PORT = 8001


def build_servers(lan: bool = False) -> tuple[uvicorn.Server, uvicorn.Server]:
    client_host = "0.0.0.0" if lan else "127.0.0.1"
    client_cfg = uvicorn.Config(client.app, host=client_host, port=CLIENT_PORT)
    admin_cfg = uvicorn.Config(admin.app, host="127.0.0.1", port=ADMIN_PORT)
    return uvicorn.Server(client_cfg), uvicorn.Server(admin_cfg)


async def _run(lan: bool) -> None:
    db.init_db()
    client_srv, admin_srv = build_servers(lan=lan)
    await asyncio.gather(client_srv.serve(), admin_srv.serve())


def main() -> None:
    parser = argparse.ArgumentParser(description="Start Photo Priority servers.")
    parser.add_argument(
        "--lan",
        action="store_true",
        default=True,
        help="Expose only the client server (port 8000) on your local network (enabled by default).",
    )
    args = parser.parse_args()
    asyncio.run(_run(lan=args.lan))


if __name__ == "__main__":
    main()

