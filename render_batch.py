#!/usr/bin/env python3
"""
Batch Block-Speed Renderer

Renders the same HTML visualization at multiple block speeds by scaling
the total frame count. A slower speed means more frames (longer video)
so the blocks take more time to fill the grid.

Usage:
    python render_batch.py tetris_visualization.html --base-duration 70

    The base duration is your "speed 1.0" render length (seconds).
    The script renders speeds 0.90, 0.91, ..., 1.00 automatically.

    Outputs:
        output_speed_0.90.mp4  (longest — slowest blocks)
        output_speed_0.91.mp4
        ...
        output_speed_1.00.mp4  (shortest — fastest blocks)

Requirements:
    Same as render_to_video.py (playwright + chromium + ffmpeg)

Tips:
    - Run with --speeds to override the default range
      e.g. --speeds 0.90 0.95 1.00
    - Use --fps 60 for 60fps output (default)
    - The HTML only needs to be generated once
"""

import sys
import argparse
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        description='Render HTML visualization at multiple block speeds')
    parser.add_argument('html_file',
                        help='Path to the HTML visualization file')
    parser.add_argument('--base-duration', '-d', type=float, required=True,
                        help='Duration in seconds for speed=1.0 render')
    parser.add_argument('--fps', type=int, default=60,
                        help='Frames per second (default: 60)')
    parser.add_argument('--speeds', type=float, nargs='+',
                        default=[round(0.90 + i * 0.01, 2) for i in range(11)],
                        help='Speed values to render (default: 0.90 to 1.00 step 0.01)')
    parser.add_argument('--output-dir', '-o', default='.',
                        help='Directory for output MP4 files (default: current dir)')
    args = parser.parse_args()

    html_path = Path(args.html_file)
    if not html_path.exists():
        print(f"Error: HTML file not found: {html_path}")
        sys.exit(1)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    speeds = sorted(args.speeds)
    print(f"HTML:          {html_path}")
    print(f"Base duration: {args.base_duration}s at speed 1.0")
    print(f"FPS:           {args.fps}")
    print(f"Speeds:        {speeds}")
    print(f"Output dir:    {output_dir.resolve()}")
    print()

    results = []

    for speed in speeds:
        # At speed S, blocks move S× as fast, so we need base/S seconds to fit
        # the same number of blocks — i.e. slower speed = longer video.
        duration = round(args.base_duration / speed, 1)
        output_name = f"output_speed_{speed:.2f}.mp4"
        output_path = output_dir / output_name

        print("=" * 60)
        print(f"Speed {speed:.2f}  →  {duration}s  →  {output_name}")
        print("=" * 60)

        cmd = [
            sys.executable, 'render_to_video.py',
            str(html_path),
            str(output_path),
            '--duration', str(int(duration) + 1),   # +1s safety margin
            '--fps', str(args.fps),
        ]

        try:
            subprocess.run(cmd, check=True)
            results.append((speed, output_path, True))
            print(f"  ✓ Done: {output_path}\n")
        except subprocess.CalledProcessError as e:
            results.append((speed, output_path, False))
            print(f"  ✗ Failed (exit {e.returncode})\n")

    print("=" * 60)
    print("BATCH COMPLETE")
    print("=" * 60)
    ok  = [(s, p) for s, p, ok in results if ok]
    bad = [(s, p) for s, p, ok in results if not ok]
    for speed, path in ok:
        print(f"  ✓  speed {speed:.2f}  →  {path.name}")
    for speed, path in bad:
        print(f"  ✗  speed {speed:.2f}  →  FAILED")
    print(f"\n{len(ok)}/{len(results)} renders succeeded.")


if __name__ == '__main__':
    main()
