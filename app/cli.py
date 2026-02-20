import os
import argparse

import jwt as pyjwt


def create_token(service: str, account_id: str | None = None) -> str:
    secret = os.environ.get("JWT_SECRET", "change-me")
    payload = {"service": service}
    if account_id:
        payload["account_id"] = account_id
    return pyjwt.encode(payload, secret, algorithm="HS256")


def main():
    parser = argparse.ArgumentParser(description="LLM Gateway CLI")
    sub = parser.add_subparsers(dest="command")

    token_parser = sub.add_parser("create-token")
    token_parser.add_argument("--service", required=True)
    token_parser.add_argument("--account-id", default=None)

    args = parser.parse_args()
    if args.command == "create-token":
        token = create_token(args.service, args.account_id)
        print(token)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
