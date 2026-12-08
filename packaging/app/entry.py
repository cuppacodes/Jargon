"""Entry point of the packaged app: no arguments means "run the app"."""

import sys

from jargon.cli import main

main(sys.argv[1:] or ["app"])
