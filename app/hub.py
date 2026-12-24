#!/usr/bin/env python3
"""Start uslugi DomHub (ExecStart w domhub.service). Caly kod jest w pakiecie domhub/."""
from domhub.hub import main

if __name__ == "__main__":
    main()
