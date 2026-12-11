"""Validate the root Compose model without printing its resolved configuration."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Validate compose.yaml')
    parser.parse_args()
    raise SystemExit(subprocess.run(['docker', 'compose', '-f', 'compose.yaml', 'config', '--quiet'], cwd=ROOT).returncode)
