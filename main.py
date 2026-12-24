"""Compatibilidad: ``python main.py`` equivale a ``python -m jarvis``."""

import sys

from jarvis.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
