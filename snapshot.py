"""
Snapshot generator - runs main.py once and saves CLEAN (no colors) output
to a single text file you can copy-paste directly to chat / Cascade / friends.

Usage:
  py snapshot.py                  # creates snapshot.txt with everything
  py snapshot.py --portfolio 270  # custom portfolio size

The file will be openable in Notepad with proper UTF-8 (sparklines, bars).
"""
import argparse
import os
import re
import subprocess
import sys
from datetime import datetime


def strip_ansi(text: str) -> str:
    """Remove ANSI color escape sequences for clean text output."""
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--portfolio', type=float, default=270)
    parser.add_argument('--output', default='snapshot.txt')
    args = parser.parse_args()

    print(f"Generating snapshot... (this takes ~30 seconds)")

    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    # Disable colors so the output is clean text
    env['NO_COLOR'] = '1'
    env['ANSI_COLORS_DISABLED'] = '1'

    result = subprocess.run(
        ['py', 'main.py', '--once', '--portfolio', str(args.portfolio)],
        capture_output=True,
        text=True,
        encoding='utf-8',
        env=env,
        cwd=os.path.dirname(os.path.abspath(__file__)) or '.',
    )

    output = result.stdout + (result.stderr if result.returncode != 0 else "")
    clean = strip_ansi(output)

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = (
        f"{'=' * 90}\n"
        f"  SNAPSHOT generated at {timestamp}\n"
        f"  Portfolio size: ${args.portfolio:.0f}\n"
        f"{'=' * 90}\n\n"
    )

    with open(args.output, 'w', encoding='utf-8') as f:
        f.write(header)
        f.write(clean)

    file_size = os.path.getsize(args.output)
    print(f"\n✓ Saved to {args.output}  ({file_size:,} bytes)")
    print(f"  Open with: notepad {args.output}")
    print(f"  Or:        Get-Content {args.output} -Encoding UTF8")
    print(f"\nCopy entire content of that file to share.")


if __name__ == '__main__':
    main()
