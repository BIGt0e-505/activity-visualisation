#!/usr/bin/env python3
"""
HTML to Video Renderer

Records the Three.js visualization HTML to an MP4 video file.

Usage:
    python render_to_video.py visualization.html output.mp4

Requirements:
    pip install playwright
    playwright install chromium

The script will:
1. Open the HTML in a headless browser at 1080x1920
2. Press SPACE to start the animation
3. Capture frames and encode to MP4
"""

import sys
import subprocess

# Check dependencies
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("=" * 60)
    print("Playwright is required. Install with:")
    print("  pip install playwright")
    print("  playwright install chromium")
    print("=" * 60)
    sys.exit(1)

import os
import time
import argparse
from pathlib import Path


def render_html_to_video(html_path, output_path, duration_seconds=70, fps=30):
    """
    Render an HTML file to video using headless Chrome.
    
    Args:
        html_path: Path to the HTML file
        output_path: Output MP4 path
        duration_seconds: How long to record
        fps: Frames per second
    """
    html_path = Path(html_path).resolve()
    output_path = Path(output_path).resolve()
    
    if not html_path.exists():
        print(f"Error: HTML file not found: {html_path}")
        sys.exit(1)
    
    # Create frames directory
    frames_dir = output_path.parent / "frames_temp"
    frames_dir.mkdir(exist_ok=True)
    
    print(f"Recording: {html_path}")
    print(f"Output: {output_path}")
    print(f"Duration: {duration_seconds}s at {fps}fps")
    print(f"Resolution: 1080x1920 (YouTube Shorts)")
    print()
    
    total_frames = duration_seconds * fps
    frame_interval = 1000 / fps  # ms between frames
    
    with sync_playwright() as p:
        # Launch browser headless - we control frame advance manually
        print("Launching browser...")
        browser = p.chromium.launch(
            headless=True,
            args=['--disable-gpu']
        )
        
        # Create page with exact dimensions
        context = browser.new_context(
            viewport={'width': 1080, 'height': 1920},
            device_scale_factor=1,
        )
        page = context.new_page()
        
        # Load HTML
        print("Loading HTML...")
        page.goto(f"file://{html_path}")
        page.wait_for_load_state('networkidle')
        
        # Check if advanceFrame function exists
        has_advance = page.evaluate("typeof window.advanceFrame === 'function'")
        
        if has_advance:
            # Initialize render mode immediately to prevent auto-play
            page.evaluate("window.advanceFrame(0, 1)")
            time.sleep(1)  # Let Three.js fully initialize
        
        if has_advance:
            print(f"Rendering {total_frames} frames (manual advance)...")
            
            for frame_num in range(total_frames):
                # Advance animation to this frame
                page.evaluate(f"window.advanceFrame({frame_num}, {total_frames})")
                
                # Save frame
                frame_path = frames_dir / f"frame_{frame_num:05d}.png"
                page.screenshot(path=str(frame_path))
                
                # Progress
                if frame_num % 100 == 0:
                    pct = (frame_num / total_frames) * 100
                    print(f"  Frame {frame_num}/{total_frames} ({pct:.0f}%)")
        else:
            # Fallback: real-time capture (slower)
            print("No advanceFrame found, using real-time capture...")
            print("(This will take the full duration)")
            
            page.keyboard.press('Space')
            time.sleep(1)
            
            start_time = time.time()
            for frame_num in range(total_frames):
                target_time = start_time + (frame_num / fps)
                now = time.time()
                if target_time > now:
                    time.sleep(target_time - now)
                
                frame_path = frames_dir / f"frame_{frame_num:05d}.png"
                page.screenshot(path=str(frame_path))
                
                if frame_num % fps == 0:
                    print(f"  {time.time() - start_time:.0f}s elapsed")
        
        browser.close()
    
    print("\nEncoding video with ffmpeg...")
    
    # Use ffmpeg to encode frames to video
    ffmpeg_cmd = [
        'ffmpeg', '-y',
        '-framerate', str(fps),
        '-i', str(frames_dir / 'frame_%05d.png'),
        '-c:v', 'libx264',
        '-preset', 'slow',
        '-crf', '18',
        '-pix_fmt', 'yuv420p',
        '-movflags', '+faststart',
        str(output_path)
    ]
    
    try:
        subprocess.run(ffmpeg_cmd, check=True)
        print(f"\nVideo saved: {output_path}")
    except FileNotFoundError:
        print("\nError: ffmpeg not found!")
        print("Install ffmpeg and add it to your PATH")
        print(f"Frames saved in: {frames_dir}")
        return
    except subprocess.CalledProcessError as e:
        print(f"\nError encoding video: {e}")
        print(f"Frames saved in: {frames_dir}")
        return
    
    # Clean up frames
    print("Cleaning up frames...")
    for f in frames_dir.glob("*.png"):
        f.unlink()
    frames_dir.rmdir()
    
    print("Done!")


def main():
    parser = argparse.ArgumentParser(description='Render HTML visualization to MP4 video')
    parser.add_argument('html_file', help='Path to the HTML visualization file')
    parser.add_argument('output', nargs='?', default='visualization.mp4', help='Output MP4 file')
    parser.add_argument('--duration', '-d', type=int, default=65, help='Duration in seconds (default: 65, tuned for speed 0.925)')
    parser.add_argument('--fps', type=int, default=60, help='Frames per second (default: 60)')
    
    args = parser.parse_args()
    
    render_html_to_video(args.html_file, args.output, args.duration, args.fps)


if __name__ == '__main__':
    main()
