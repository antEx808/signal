"""Load config/public.yaml (data definitions only)."""
from pathlib import Path
import yaml

CFG_PATH = Path(__file__).resolve().parents[1] / "config" / "public.yaml"


def load_config(path=CFG_PATH):
    with open(path) as f:
        return yaml.safe_load(f)
