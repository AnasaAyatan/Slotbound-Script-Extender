"""Windows launcher for the isolated SBSE loader check."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.runtime.game_loader_test import main
    sys.exit(main())
