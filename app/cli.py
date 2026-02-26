import os
import secrets
import argparse


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def main():
    parser = argparse.ArgumentParser(description="LLM Gateway CLI")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("generate-token", help="Generate a random API token")

    args = parser.parse_args()
    if args.command == "generate-token":
        print(generate_token())
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
