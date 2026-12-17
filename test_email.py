"""Standalone fictional SMTP test; no browser or grade database access."""
import sys
from grade_delivery.__main__ import main

if __name__ == "__main__":
    sys.argv.append("test-email")
    sys.exit(main())
