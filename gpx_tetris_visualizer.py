#!/usr/bin/env python3
"""
GPX to 3D Tetris Visualization  (v4)

Zero-gap Tetris: every cell in the grid is filled using a snake
(boustrophedon) pattern so adjacent cells always touch.  Each
activity claims N cells forming a connected polyomino piece.

Orthographic camera guarantees pixel-perfect fit within the
YouTube Shorts frame.  Blocks fall from the top, slide sideways,
and rotate into position.

Usage:
    python gpx_tetris_visualizer.py /path/to/gpx/folder
    python render_to_video.py tetris_visualization.html output.mp4

Requirements:  pip install gpxpy
"""

import os, sys, json, math, random, argparse
from datetime import datetime
from pathlib import Path

try:
    import gpxpy, gpxpy.gpx
except ImportError:
    print("Error: gpxpy required.  pip install gpxpy"); sys.exit(1)

# ==================================================================
#  COLORS  — distance in miles → HSL
# ==================================================================
COLORS = {
    2:(200,80,55), 3:(190,75,50), 4:(170,70,48), 5:(155,70,45),
    6:(130,65,45), 7:(110,65,45), 8:(60,70,50),  9:(45,75,50),
    10:(30,80,50), 11:(15,80,50), 12:(350,75,55), 13:(340,80,50),
    14:(330,85,50),
}
def get_color(m): return COLORS.get(max(2,min(14,m)), (130,65,45))

# ==================================================================
#  GPX PARSING
# ==================================================================
def parse_gpx(fp):
    try:
        with open(fp,'r',encoding='utf-8') as f: gpx = gpxpy.parse(f)
        at = 'unknown'
        for tr in gpx.tracks:
            tn=(tr.name or'').lower(); tt=(tr.type or'').lower()
            if any(w in tn or w in tt for w in
                   ['bike','biking','cycling','cycle','ride','bicycle']):
                at='biking'; break
            elif any(w in tn or w in tt for w in
                     ['walk','walking','hike','hiking','run','running','jog']):
                at='walking'; break
        if at=='unknown' and gpx.name:
            nl=gpx.name.lower()
            if any(w in nl for w in ['bike','cycling','cycle','ride']):
                at='biking'
            elif any(w in nl for w in ['walk','hike','run','jog']):
                at='walking'
        tm=0; ft=lt=None
        for tr in gpx.tracks:
            for seg in tr.segments:
                tm += (seg.length_3d() if seg.has_elevations()
                       else seg.length_2d())
                for pt in seg.points:
                    if pt.time:
                        if ft is None or pt.time<ft: ft=pt.time
                        if lt is None or pt.time>lt: lt=pt.time
        dm = tm*0.000621371
        ds = (lt-ft).total_seconds() if ft and lt else 0
        if at=='unknown' and ds>0:
            at='walking' if dm/(ds/3600)<7 else 'biking'
        dt = ft if ft else datetime.fromtimestamp(os.path.getmtime(fp))
        return {'date':dt.isoformat() if dt else None,
                'date_display':dt.strftime('%b %d, %Y') if dt else 'Unknown',
                'month_display':dt.strftime('%b %Y') if dt else 'Unknown',
                'distance_miles':round(dm,2), 'activity_type':at}
    except Exception as e:
        print(f"  Warn: {fp}: {e}"); return None


def collect_activities(folder, start_date=None, filt='walking'):
    gf = list(Path(folder).glob('*.gpx'))+list(Path(folder).glob('*.GPX'))
    seen=set()
    gf=[f for f in gf
        if not(str(f).lower() in seen or seen.add(str(f).lower()))]
    print(f"Found {len(gf)} GPX files")
    acts=[]
    for p in gf:
        a=parse_gpx(p)
        if not a or a['distance_miles']<=0: continue
        if start_date and a['date']:
            dt=datetime.fromisoformat(a['date'].replace('Z','+00:00'))
            if dt.replace(tzinfo=None)<start_date: continue
        if filt!='all' and a['activity_type']!=filt: continue
        acts.append(a)
    acts.sort(key=lambda x: x['date'] or '')
    seen=set(); dd=[]
    for a in acts:
        if not a['date']: continue
        k=f"{a['date'][:10]}_{round(a['distance_miles'],1)}"
        if k not in seen: seen.add(k); dd.append(a)
    acts=dd; tot=0
    for a in acts:
        tot+=a['distance_miles']; a['cumulative_miles']=round(tot,2)
    for i,a in enumerate(acts):
        print(f"  [{i+1:3d}] {a['date_display']}: "
              f"{a['distance_miles']:.1f} mi (cum {a['cumulative_miles']:.1f})")
    print(f"\n{len(acts)} activities, {tot:.1f} mi total")
    return acts

# ==================================================================
#  SMART ROUNDING
# ==================================================================
def smart_round(activities, target):
    actual=sum(a['distance_miles'] for a in activities)
    eff=min(target, int(actual))
    fl=[max(2,min(14,int(a['distance_miles']))) for a in activities]
    rems=[a['distance_miles']-f for a,f in zip(activities,fl)]
    deficit=eff-sum(fl)
    if deficit>0:
        for i in sorted(range(len(activities)),
                        key=lambda i:rems[i], reverse=True):
            if deficit<=0: break
            if fl[i]<14: fl[i]+=1; deficit-=1
    elif deficit<0:
        for i in sorted(range(len(activities)),
                        key=lambda i:rems[i]):
            if deficit>=0: break
            if fl[i]>2: fl[i]-=1; deficit+=1
    print(f"Smart round: {actual:.1f} -> {sum(fl)} mi (target {eff})")
    return fl

# ==================================================================
#  ADAPTIVE GRID + BOUSTROPHEDON FILL
#  Snake pattern: even rows go left→right, odd rows right→left.
#  Every cell is filled.  Each activity's cells are always adjacent.
# ==================================================================
SCREEN_W = 1080
SCREEN_H = 1920
HUD_H    = 390   # px reserved for HUD at top
LEGEND_H = 75    # px reserved for legend at bottom
MARGIN   = 40    # px side margins

def choose_grid(total_cells):
    """Pick grid_w, grid_h, cell_px to maximise cell size while
    fitting in the available screen zone."""
    avail_w = SCREEN_W - 2 * MARGIN   # 1000
    avail_h = SCREEN_H - HUD_H - LEGEND_H  # 1455

    best = None
    for gw in range(16, 42):
        gh = math.ceil(total_cells / gw)
        cell = min(avail_w / gw, avail_h / gh)
        actual_w = gw * cell
        actual_h = gh * cell
        if actual_w <= avail_w and actual_h <= avail_h:
            if best is None or cell > best[0]:
                best = (cell, gw, gh)

    if best is None:
        # Fallback
        gw = 26; gh = math.ceil(total_cells / gw)
        cell = min(avail_w / gw, avail_h / gh)
        best = (cell, gw, gh)

    cell_px, gw, gh = best
    print(f"Grid: {gw}×{gh} = {gw*gh} cells, "
          f"cell={cell_px:.1f}px, "
          f"grid={gw*cell_px:.0f}×{gh*cell_px:.0f}px")
    return gw, gh, cell_px


def boustrophedon_fill(rounded_miles, grid_w, grid_h):
    """
    Fill grid in snake order.  Returns list of pieces, each with
    'cells' = list of (col, row) grid positions.
    
    Even rows: left to right  (col 0, 1, 2, ...)
    Odd rows:  right to left  (col W-1, W-2, W-1, ...)
    """
    # Build the snake-order cell sequence
    cell_sequence = []
    for row in range(grid_h):
        if row % 2 == 0:
            for col in range(grid_w):
                cell_sequence.append((col, row))
        else:
            for col in range(grid_w - 1, -1, -1):
                cell_sequence.append((col, row))

    # Assign cells to activities
    pieces = []
    idx = 0
    for act_i, miles in enumerate(rounded_miles):
        cells = []
        for _ in range(miles):
            if idx < len(cell_sequence):
                cells.append(cell_sequence[idx])
                idx += 1
        if cells:
            pieces.append({
                'cells': cells,
                'act_idx': act_i,
                'miles': miles,
            })

    filled = sum(len(p['cells']) for p in pieces)
    total_grid = grid_w * grid_h
    print(f"Boustrophedon fill: {filled}/{total_grid} cells filled "
          f"({filled/total_grid*100:.1f}%), {total_grid-filled} empty at top")

    # Compute which piece index completes each row
    # row_fill_count[row] tracks how many cells have been placed
    row_fill = [0] * grid_h
    row_complete_at = {}  # row -> piece index that completes it
    for pi, p in enumerate(pieces):
        for col, row in p['cells']:
            row_fill[row] += 1
            if row_fill[row] == grid_w:
                row_complete_at[row] = pi

    print(f"  Rows fully completed: {len(row_complete_at)}/{grid_h}")
    return pieces, row_complete_at


# ==================================================================
#  SMILEY PIXEL MAP
#  Defines a 22×22 8-bit smiley, centred on the grid.
#  Returns a dict {col_row: type} where:
#    1 = face (yellow)
#    2 = feature — eyes / mouth (dark chocolate)
# ==================================================================
# ==================================================================
#  SMILEY PIXEL MAP
#  21×21 circle (radius 9, center col 10, row 10).
#  '#' = face (yellow)   'o' = feature/dark (eyes + mouth)
#  '.' = outside
# ==================================================================
SMILEY_PATTERN = [
    ".....................",   # row 0
    ".........###.........",  # row 1   <- N tip: 3 wide
    "......#########......",  # row 2
    ".....###########.....",  # row 3
    "....#############....",  # row 4
    "...###############...",  # row 5
    "..#################..",  # row 6
    "..###oo#######oo###..",  # row 7   <- eyes
    "..###oo#######oo###..",  # row 8   <- eyes
    ".###################.",  # row 9   <- E/W bump row (added)
    ".###################.",  # row 10  <- widest row
    ".###################.",  # row 11  <- E/W bump row (added)
    "..#################..",  # row 12
    "..###o#########o###..",  # row 13  <- smile corners
    "..####o#######o####..",  # row 14  <- smile sides
    "...####ooooooo####...",  # row 15  <- smile bottom
    "....#############....",  # row 16
    ".....###########.....",  # row 17
    "......#########......",  # row 18
    ".........###.........",  # row 19  <- S tip: 3 wide
    ".....................",   # row 20
]

def build_smiley_map(grid_w, grid_h):
    pat = SMILEY_PATTERN
    pw = max(len(r) for r in pat)
    ph = len(pat)
    col0 = (grid_w - pw) // 2
    row0 = (grid_h - ph) // 2

    result = {}
    for r, row_str in enumerate(pat):
        for c, ch in enumerate(row_str):
            if ch == '#':
                result[f"{col0+c}_{row0+r}"] = 1   # face
            elif ch == 'o':
                result[f"{col0+c}_{row0+r}"] = 2   # feature (dark)
    return result, col0, row0


# ==================================================================
#  HTML GENERATION
# ==================================================================
def generate_html(activities, pieces, rounded, grid_w, grid_h, cell_px,
                  row_complete_at, out_path, target, chroma_key=False):
    bg_css = '#ff00ff' if chroma_key else '#080810'
    bg_hex = '0xff00ff' if chroma_key else '0x080810'

    smiley_map, _, _ = build_smiley_map(grid_w, grid_h)
    smj = json.dumps(smiley_map)
    blocks = []
    rm_total = 0.0
    rng = random.Random(123)

    for p in pieces:
        act = activities[p['act_idx']]
        rm = p['miles']
        rm_total += act['distance_miles']
        h, s, l = get_color(rm)
        # Random spawn column for drop animation
        spawn_col = rng.randint(0, grid_w - 1)
        # Random rotation (0, 1, 2, or 3 quarter-turns)
        spawn_rot = rng.randint(0, 3)
        # Which rows does this piece touch?
        rows_touched = sorted(set(c[1] for c in p['cells']))
        blocks.append({
            'cells': p['cells'],
            'miles': rm,
            'cumMiles': round(rm_total, 2),
            'date': act['date_display'],
            'isoDate': act['date'][:10] if act['date'] else '',
            'month': act['month_display'],
            'h': h, 's': s, 'l': l,
            'spawnCol': spawn_col,
            'spawnRot': spawn_rot,
            'rows': rows_touched,
        })

    bj = json.dumps(blocks)
    # Map: row number -> block index that completes it
    rcj = json.dumps(row_complete_at)
    total_rounded = sum(rounded)

    # Grid pixel dimensions
    grid_px_w = grid_w * cell_px
    grid_px_h = grid_h * cell_px
    # Grid position on screen: centred horizontally, anchored at bottom
    grid_left = (SCREEN_W - grid_px_w) / 2
    grid_bottom = SCREEN_H - LEGEND_H
    grid_top = grid_bottom - grid_px_h

    html = f'''<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<title>TrailTrackerXP - Tetris {target} Miles</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:{bg_css};overflow:hidden;font-family:'Segoe UI',system-ui,sans-serif}}
#c{{width:1080px;height:1920px;position:relative}}
canvas{{display:block}}
#hud{{position:absolute;top:0;left:0;width:100%;height:100%;pointer-events:none;overflow:hidden}}

#miles{{position:absolute;top:45px;width:100%;text-align:center;
  font-size:110px;font-weight:900;
  background:linear-gradient(160deg,#a8e6a3 0%,#4CAF50 30%,#81C784 50%,#2E7D32 70%,#66BB6A 85%,#c8f0c4 100%);
  -webkit-background-clip:text;-webkit-text-fill-color:transparent;
  background-clip:text}}
#label{{position:absolute;top:170px;width:100%;text-align:center;
  font-size:26px;color:rgba(255,255,255,0.6);letter-spacing:8px}}
#month{{position:absolute;top:215px;width:100%;text-align:center;
  font-size:48px;font-weight:700;color:#fff;letter-spacing:5px}}
#counter{{position:absolute;top:282px;width:100%;text-align:center;
  font-size:18px;color:rgba(255,255,255,0.4)}}

#bars{{position:absolute;top:315px;left:90px;right:90px}}
.bar-bg{{height:13px;background:rgba(255,255,255,0.05);border-radius:7px;
  border:1px solid rgba(100,180,255,0.15)}}
#year-bar{{height:100%;width:100%;
  background:linear-gradient(90deg,#1565C0,#42A5F5,#90CAF9);
  border-radius:6px;transition:width 0.3s}}
.bar-labels{{display:flex;justify-content:space-between;
  margin-top:3px;font-size:15px;color:rgba(255,255,255,0.4)}}
#year-label{{color:#42A5F5;font-weight:bold}}
#miles-bar-wrap{{margin-top:8px}}
.miles-bar-bg{{height:13px;background:rgba(255,255,255,0.05);border-radius:7px;
  border:1px solid rgba(76,175,80,0.15)}}
#miles-bar{{height:100%;width:0%;
  background:linear-gradient(90deg,#2E7D32,#4CAF50,#81C784);
  border-radius:6px;transition:width 0.3s}}
#goal-label{{color:#4CAF50;font-weight:bold}}

#legend{{position:absolute;bottom:25px;left:0;width:100%;
  display:flex;justify-content:center;gap:10px;flex-wrap:wrap;padding:0 40px}}
.leg{{display:flex;align-items:center;gap:4px;
  font-size:14px;color:rgba(255,255,255,0.4)}}
.leg-box{{width:14px;height:14px;border-radius:2px;
  border:1px solid rgba(255,255,255,0.3)}}
#ctrl{{position:absolute;bottom:5px;width:100%;text-align:center;
  font-size:12px;color:rgba(255,255,255,0.12)}}
</style>
</head>
<body>
<div id="c">
  <div id="hud">
    <div id="miles">0</div>
    <div id="label">MILES WALKED</div>
    <div id="month"></div>
    <div id="counter">0 / {len(activities)}</div>
    <div id="bars">
      <div><div class="bar-bg"><div id="year-bar"></div></div>
        <div class="bar-labels"><span id="days-left">365 days left</span>
        <span id="year-label">1 YEAR</span></div></div>
      <div id="miles-bar-wrap"><div class="miles-bar-bg"><div id="miles-bar"></div></div>
        <div class="bar-labels"><span id="miles-progress">0 mi</span>
        <span id="goal-label">{target} MILES</span></div></div>
    </div>
    <div id="legend"></div>
    <div id="ctrl">SPACE: play &middot; R: restart &middot; +/-: speed</div>
  </div>
  <div id="intro-fade" style="position:absolute;top:0;left:0;width:100%;height:100%;background:#000;opacity:1;pointer-events:none"></div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
<script>
// =============================================================
var BLOCKS = {bj};
var ROW_COMPLETE = {rcj};  // row_number -> block index that completes it
var SMILEY = {smj};        // "col_row" -> 1 (face) or 2 (feature/dark)
var TARGET = {target};
var TOTAL_ACT = {len(activities)};
var GRID_W = {grid_w};
var GRID_H = {grid_h};
var CELL_PX = {cell_px:.4f};
var FIRST_DATE = "{activities[0]['date'][:10] if activities else ''}";
var FIRST_MONTH = "{activities[0]['month_display'].upper() if activities else ''}";

// Screen layout
var SW = 1080, SH = 1920;
var GRID_PX_W = GRID_W * CELL_PX;
var GRID_PX_H = GRID_H * CELL_PX;
// Grid bottom sits just above the legend area
var GRID_BOTTOM_Y = SH - {LEGEND_H};
var GRID_TOP_Y = GRID_BOTTOM_Y - GRID_PX_H;
var GRID_LEFT = (SW - GRID_PX_W) / 2;

// 3D: map pixel coords to world coords
// Orthographic camera spans the full screen.
// world_x = pixel_x - SW/2    (so centre=0)
// world_y = SH/2 - pixel_y    (flip Y so up is positive)
// In world space:
//   grid bottom:  world_y = SH/2 - GRID_BOTTOM_Y
//   grid top:     world_y = SH/2 - GRID_TOP_Y
var WORLD_GRID_BOTTOM = SH / 2 - GRID_BOTTOM_Y;
var WORLD_GRID_TOP    = SH / 2 - GRID_TOP_Y;
var WORLD_GRID_LEFT   = GRID_LEFT - SW / 2;

// CELL size in world units = CELL_PX (1:1 mapping with ortho camera)
var CELL = CELL_PX;

// Tilt angle for 3D depth effect
var TILT = 0.22;  // ~13 degrees

// Drop animation
var DROP_FRAMES = 35;
var SPAWN_INTERVAL = 8;

// Impact effect: 0 = off, 1 = gentle, 3 = solid, 5 = heavy, 8 = earthquake
var IMPACT = 3.5;
// Spring physics for settle-back (stiffness and damping)
var IMPACT_SPRING = 0.12;    // how hard the spring pulls back (0.05=slow, 0.2=snappy)
var IMPACT_DAMPING = 0.78;   // velocity damping per frame (0.7=fast stop, 0.9=wobbly)
// How far (in grid cells) the impact radiates
var IMPACT_RADIUS = 6;

// =============================================================
var scene, camera, renderer, gridGroup;
var orthoCamera, perspCamera;
var blockGroups = [];
var blockIdx = 0;
var playing = false;
var renderMode = false;
var speed = 1;
var globalFrame = 0;
var sweepLight = null;

// Intro sequence state
var INTRO_FRAMES = 180;   // 6 seconds at 30fps
var introDone = false;
var hud3D = {{}};

function init() {{
    if (scene) return;
    scene = new THREE.Scene();
    scene.background = new THREE.Color({bg_hex});

    // Orthographic camera: 1:1 with pixel coordinates (used for main animation)
    orthoCamera = new THREE.OrthographicCamera(
        -SW/2, SW/2,
        SH/2, -SH/2,
        1, 2000
    );
    orthoCamera.position.set(0, 0, 500);
    orthoCamera.lookAt(0, 0, 0);

    // Perspective camera for the intro flyover sequence
    perspCamera = new THREE.PerspectiveCamera(29, SW / SH, 1, 5000);
    perspCamera.position.set(340, 880, 750);
    perspCamera.lookAt(new THREE.Vector3(0, 850, 0));

    // Start with perspective for intro; switched to ortho after INTRO_FRAMES
    camera = perspCamera;

    renderer = new THREE.WebGLRenderer({{ antialias: true }});
    renderer.setSize(SW, SH);
    document.getElementById('c').prepend(renderer.domElement);

    // Lighting — matching original sphere visualization
    scene.add(new THREE.AmbientLight(0xffffff, 0.4));

    var dirLight = new THREE.DirectionalLight(0xffffff, 0.8);
    dirLight.position.set(100, 500, 300);
    scene.add(dirLight);

    var pointLight = new THREE.PointLight(0xffffff, 0.6, 1500);
    pointLight.position.set(-200, 400, 200);
    scene.add(pointLight);

    var rimLight = new THREE.DirectionalLight(0x88ccff, 0.4);
    rimLight.position.set(-100, 200, -300);
    scene.add(rimLight);

    // SWING LIGHT — single point behind camera, swings L-R every 16th walk
    sweepLight = new THREE.PointLight(0xffeedd, 1.1, 2200, 1.5);
    sweepLight.position.set(0, 300, 850);
    scene.add(sweepLight);

    // Grid container group - tilted slightly for 3D depth
    gridGroup = new THREE.Group();
    gridGroup.rotation.x = -TILT;
    var gridCentreWorldY = (WORLD_GRID_BOTTOM + WORLD_GRID_TOP) / 2;
    gridGroup.position.set(
        WORLD_GRID_LEFT + GRID_PX_W / 2,
        gridCentreWorldY,
        0
    );
    scene.add(gridGroup);

    // Spawn Y: very top of the screen in grid-local coords (+ a bit above)
    // Screen top in world = SH/2.  Grid-local Y = worldY - gridCentreWorldY
    window.SPAWN_LOCAL_Y = SH / 2 - gridCentreWorldY + CELL * 3;

    // Floor line (bottom of grid, in grid-local coords)
    var halfH = GRID_PX_H / 2;
    var flGeo = new THREE.PlaneGeometry(GRID_PX_W + 4, 1.5);
    var flMat = new THREE.MeshBasicMaterial({{
        color: 0x4CAF50, transparent: true, opacity: 0.25 }});
    var fl = new THREE.Mesh(flGeo, flMat);
    fl.position.set(0, -halfH - 1, 0);
    gridGroup.add(fl);

    // Side boundary lines
    for (var side = -1; side <= 1; side += 2) {{
        var sg = new THREE.PlaneGeometry(1, GRID_PX_H);
        var sm = new THREE.MeshBasicMaterial({{
            color: 0x4CAF50, transparent: true, opacity: 0.1 }});
        var s = new THREE.Mesh(sg, sm);
        s.position.set(side * GRID_PX_W / 2, 0, 0);
        gridGroup.add(s);
    }}

    buildLegend();
    create3DHud();
    // HTML HUD hidden during intro; 3D text takes its place
    document.getElementById('hud').style.opacity = '0';
    document.addEventListener('keydown', onKey);
    requestAnimationFrame(tick);
}}

function buildLegend() {{
    var legend = document.getElementById('legend');
    var ranges = [[2,3,'2-3'],[4,5,'4-5'],[6,7,'6-7'],
                  [8,9,'8-9'],[10,11,'10-11'],[12,14,'12-14']];
    ranges.forEach(function(r) {{
        var b = BLOCKS.find(function(bl){{
            return bl.miles>=r[0] && bl.miles<=r[1]; }});
        if (!b) return;
        var d=document.createElement('div'); d.className='leg';
        var box=document.createElement('div'); box.className='leg-box';
        box.style.background='hsla('+b.h+','+b.s+'%,'+b.l+'%,0.25)';
        box.style.borderColor='hsl('+b.h+','+b.s+'%,'+b.l+'%)';
        d.appendChild(box);
        var t=document.createElement('span'); t.textContent=r[2]+' mi';
        d.appendChild(t); legend.appendChild(d);
    }});
}}

// =============================================================
//  3D INTRO TEXT  —  canvas-texture planes positioned in world
//  space matching the ortho HUD layout.
//  world_x = screen_x - 540   world_y = 960 - screen_y
// =============================================================
function makeTextPlane(text, opts) {{
    var fontSize = opts.fontSize || 80;
    var color    = opts.color    || '#ffffff';
    var cw = opts.cw || 1024;
    var ch = opts.ch || 256;
    var canvas = document.createElement('canvas');
    canvas.width = cw; canvas.height = ch;
    var ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, cw, ch);
    ctx.fillStyle = color;
    ctx.font = '900 ' + fontSize + 'px "Segoe UI", system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, cw / 2, ch / 2);
    var tex = new THREE.CanvasTexture(canvas);
    tex.needsUpdate = true;
    var pw = opts.worldW || cw * 0.5;
    var ph = opts.worldH || ch * 0.5;
    var geo = new THREE.PlaneGeometry(pw, ph);
    var mat = new THREE.MeshBasicMaterial({{
        map: tex, transparent: true, depthWrite: false, side: THREE.DoubleSide
    }});
    var mesh = new THREE.Mesh(geo, mat);
    mesh.visible = false;
    scene.add(mesh);
    return mesh;
}}

function create3DHud() {{
    // Large "0" miles counter  (screen centre, top:45px → world_y≈860)
    hud3D.miles = makeTextPlane('0', {{
        fontSize: 280, color: '#4CAF50',
        cw: 512, ch: 512, worldW: 360, worldH: 360
    }});
    hud3D.miles.position.set(0, 858, 5);

    // "MILES WALKED" label  (top:170px → world_y≈777)
    hud3D.label = makeTextPlane('MILES WALKED', {{
        fontSize: 46, color: 'rgba(255,255,255,0.6)',
        cw: 1024, ch: 120, worldW: 700, worldH: 84
    }});
    hud3D.label.position.set(0, 778, 5);

    // Month/date  (top:215px → world_y≈721)
    hud3D.month = makeTextPlane(FIRST_MONTH, {{
        fontSize: 92, color: '#ffffff',
        cw: 1024, ch: 200, worldW: 800, worldH: 156
    }});
    hud3D.month.position.set(0, 718, 5);

    // "1 YEAR" text  (bars area — right-side label)
    hud3D.yearLabel = makeTextPlane('1 YEAR', {{
        fontSize: 80, color: '#42A5F5',
        cw: 560, ch: 130, worldW: 340, worldH: 80
    }});
    hud3D.yearLabel.position.set(150, 641, 5);

    // "365 days left" complement
    hud3D.daysLeft = makeTextPlane('365 days left', {{
        fontSize: 58, color: 'rgba(255,255,255,0.50)',
        cw: 640, ch: 110, worldW: 380, worldH: 66
    }});
    hud3D.daysLeft.position.set(-160, 641, 5);

    // Goal miles label — second bar row (top:315+bar+label ≈ 370px → world_y≈590)
    hud3D.goalLabel = makeTextPlane(String(Math.round(TARGET)) + ' MILES', {{
        fontSize: 80, color: '#4CAF50',
        cw: 640, ch: 130, worldW: 400, worldH: 80
    }});
    hud3D.goalLabel.position.set(140, 592, 5);

    // "0 mi" progress label — second bar row, left side
    hud3D.milesProgress = makeTextPlane('0 mi', {{
        fontSize: 58, color: 'rgba(255,255,255,0.45)',
        cw: 320, ch: 110, worldW: 180, worldH: 66
    }});
    hud3D.milesProgress.position.set(-200, 592, 5);
}}

// =============================================================
//  INTRO CAMERA PATH  — perspective flyover before blocks spawn
//
//  Coordinate mapping  (ortho 1:1 → world):
//    world_x = pixel_x - 540    world_y = 960 - pixel_y
//
//  Keyframes  (f = frame number, 0–180):
//    0–60   : oblique close-up on "0 MILES WALKED"
//    60–110 : sweep sideways past date / month
//    110–148: zoom in on "1 YEAR" bar area
//    148–168: camera sweeps DOWN revealing the empty grid
//    168–180: settle at the ortho viewpoint, fade to black
// =============================================================
var INTRO_KEYS = [
    // f=0:  Oblique from upper-right, well back so the full "0 MILES WALKED" block fits
    {{f:0,   px:520,  py:950,  pz:1400, lx:0,   ly:820, lz:0, fov:30}},
    // f:70:  Glide left past month date
    {{f:70,  px:-420, py:760,  pz:1300, lx:0,   ly:720, lz:0, fov:28}},
    // f:120: Zoom in on "1 YEAR / 1000 MILES" rows.
    //        lx=160 centres on the right-side labels; fov=44 gives comfortable framing
    {{f:120, px:160,  py:655,  pz:700,  lx:160, ly:616, lz:0, fov:44}},
    // f:145: Begin pulling back — 3D text has already faded by this point
    {{f:145, px:0,    py:180,  pz:1250, lx:0,   ly:0,   lz:0, fov:55}},
    // f:168: Settle wide, camera level with scene centre
    {{f:168, px:0,    py:180,  pz:1250, lx:0,   ly:0,   lz:0, fov:60}},
    {{f:180, px:0,    py:180,  pz:1250, lx:0,   ly:0,   lz:0, fov:60}},
];

function introCamLerp(f) {{
    var keys = INTRO_KEYS;
    var k0 = keys[0], k1 = keys[keys.length - 1];
    for (var i = 0; i < keys.length - 1; i++) {{
        if (f >= keys[i].f && f < keys[i + 1].f) {{
            k0 = keys[i]; k1 = keys[i + 1]; break;
        }}
    }}
    var span = k1.f - k0.f;
    var t = span > 0 ? Math.max(0, Math.min(1, (f - k0.f) / span)) : 1;
    t = t * t * (3 - 2 * t); // smoothstep
    return {{
        px:  k0.px  + (k1.px  - k0.px)  * t,
        py:  k0.py  + (k1.py  - k0.py)  * t,
        pz:  k0.pz  + (k1.pz  - k0.pz)  * t,
        lx:  k0.lx  + (k1.lx  - k0.lx)  * t,
        ly:  k0.ly  + (k1.ly  - k0.ly)  * t,
        lz:  k0.lz  + (k1.lz  - k0.lz)  * t,
        fov: k0.fov + (k1.fov - k0.fov) * t,
    }};
}}

function updateIntroCam(f) {{
    var c = introCamLerp(f);
    perspCamera.position.set(c.px, c.py, c.pz);
    perspCamera.lookAt(c.lx, c.ly, c.lz);
    perspCamera.fov = c.fov;
    perspCamera.updateProjectionMatrix();

    // 3D HUD opacity:
    //   0-15:   fade in from 0
    //   15-125: fully visible
    //   125-145: fade OUT before pullback (so text doesn't float off screen)
    var hudAlpha;
    if (f < 15)       hudAlpha = f / 15;
    else if (f < 125) hudAlpha = 1;
    else if (f < 145) hudAlpha = 1 - (f - 125) / 20;
    else              hudAlpha = 0;

    Object.keys(hud3D).forEach(function(k) {{
        var m = hud3D[k];
        m.visible = hudAlpha > 0;
        if (m.material) m.material.opacity = hudAlpha;
    }});

    // Black overlay: starts opaque, clears by frame 15, returns to black 165-180
    var fadeEl = document.getElementById('intro-fade');
    if (fadeEl) {{
        if (f < 15) {{
            fadeEl.style.opacity = String(1 - f / 15);
        }} else if (f >= 165) {{
            fadeEl.style.opacity = String(Math.min((f - 165) / 15, 1));
        }} else {{
            fadeEl.style.opacity = '0';
        }}
    }}
}}

// =============================================================
//  GRID COORD → LOCAL WORLD COORD
//  Grid (0,0) = bottom-left.  In grid-local space the centre
//  is at (0,0), so bottom-left = (-W/2, -H/2).
// =============================================================
function gridToLocal(col, row) {{
    var x = (col + 0.5) * CELL - GRID_PX_W / 2;
    var y = (row + 0.5) * CELL - GRID_PX_H / 2;
    return [x, y];
}}

// =============================================================
//  CUSHION GEOMETRY
//  Box with flat sides/back and a spherically bulged front face.
//  segs: subdivisions on the front face (higher = smoother bulge)
//  bulge: how far the front face centre protrudes beyond the box edge
// =============================================================
function createCushionGeo(w, h, d, segs, bulge) {{
    var geo = new THREE.BoxGeometry(w, h, d, segs, segs, 1);
    var pos = geo.attributes.position;
    var halfD = d / 2;
    var eps = d * 0.02 + 0.001;  // tolerance for front-face z comparison
    for (var vi = 0; vi < pos.count; vi++) {{
        var z = pos.getZ(vi);
        if (z > halfD - eps) {{          // front face only
            var nx = pos.getX(vi) / (w / 2);
            var ny = pos.getY(vi) / (h / 2);
            var r2 = Math.min(1, nx * nx + ny * ny);
            pos.setZ(vi, z + bulge * (1 - r2));
        }}
    }}
    pos.needsUpdate = true;
    geo.computeVertexNormals();
    return geo;
}}

// =============================================================
//  PIECE CREATION
// =============================================================
// Opacity: blocks start SOLID METALLIC and fade to WIREFRAME when row completes
var FACE_SOLID = 0.9;    // face opacity when solid
var WIRE_SOLID = 0.18;   // thin wire when fresh (WebGL locks linewidth to 1px; low opacity = visually thinner)
var EMIS_SOLID = 0.4;    // emissive intensity when solid
var FACE_WIRE = 0.10;    // very faint fill when fully faded
var WIRE_WIRE = 0.45;    // edge opacity when faded
var EMIS_WIRE = 0.08;    // emissive when faded
var FADE_FRAMES = 30;    // solid→wireframe fade duration

// Depth-fade constants
var DEPTH_GREY_ROWS  = 4;   // rows buried before fully grey
var DEPTH_GREY = new THREE.Color(0x606060);  // mid-grey target

// Track row completion state
var rowCompleted = {{}};   // row -> globalFrame when completed

function createPiece(data, birthFrame) {{
    var group = new THREE.Group();
    var color = new THREE.Color();
    color.setHSL(data.h/360, data.s/100, data.l/100);

    // Piece centre in grid-local coords
    var cx = 0, cy = 0;
    for (var i = 0; i < data.cells.length; i++) {{
        var p = gridToLocal(data.cells[i][0], data.cells[i][1]);
        cx += p[0]; cy += p[1];
    }}
    cx /= data.cells.length;
    cy /= data.cells.length;

    var cs = CELL * 0.90;
    var cubeD  = cs * 0.42;           // block depth (shallower than width)
    var bulge  = cubeD * 0.68;        // front-face dome height

    for (var i = 0; i < data.cells.length; i++) {{
        var p = gridToLocal(data.cells[i][0], data.cells[i][1]);
        var lx = p[0] - cx;
        var ly = p[1] - cy;

        // Cushion geometry: flat sides/back, curved front face
        var geo = createCushionGeo(cs, cs, cubeD, 8, bulge);

        var fm = new THREE.MeshStandardMaterial({{
            color: color,
            emissive: color,
            emissiveIntensity: 0.4,
            transparent: true,
            opacity: 0,
            metalness: 0.2,
            roughness: 0.35,
        }});
        var fmesh = new THREE.Mesh(geo, fm);

        // Edges wireframe: EdgesGeometry = clean 12-edge box outline, NO face diagonals
        var edgesGeo = new THREE.EdgesGeometry(
            new THREE.BoxGeometry(cs * 1.001, cs * 1.001, cubeD * 1.001));
        var wm = new THREE.LineBasicMaterial({{
            color: color, transparent: true, opacity: 0 }});
        var wmesh = new THREE.LineSegments(edgesGeo, wm);
        wmesh.userData.wireType = 'edges';

        // Full wireframe (includes face diagonals = X) — hidden until end flash
        var fullWireGeo = new THREE.WireframeGeometry(
            new THREE.BoxGeometry(cs * 1.001, cs * 1.001, cubeD * 1.001));
        var fwm = new THREE.LineBasicMaterial({{
            color: color, transparent: true, opacity: 0 }});
        var fwmesh = new THREE.LineSegments(fullWireGeo, fwm);
        fwmesh.userData.wireType = 'full';
        fwmesh.visible = false;

        fmesh.position.set(lx, ly, 0);
        wmesh.position.set(lx, ly, 0);
        fwmesh.position.set(lx, ly, 0);
        // Tag with grid position for smiley lookup
        var cellTag = {{ col: data.cells[i][0], row: data.cells[i][1] }};
        fmesh.userData.gridCell  = cellTag;
        wmesh.userData.gridCell  = cellTag;
        fwmesh.userData.gridCell = cellTag;
        group.add(fmesh);
        group.add(wmesh);
        group.add(fwmesh);
    }}

    // Final position in grid-local space
    var finalX = cx;
    var finalY = cy;

    // Spawn from top of screen (above the HUD)
    var spawnLocalX = (data.spawnCol + 0.5) * CELL - GRID_PX_W / 2;
    var spawnLocalY = window.SPAWN_LOCAL_Y;

    // Spawn rotation
    var spawnRot = data.spawnRot * (Math.PI / 2);

    group.position.set(spawnLocalX, spawnLocalY, 0);
    group.rotation.z = spawnRot;

    group.userData = {{
        birthFrame: birthFrame,
        startX: spawnLocalX,
        startY: spawnLocalY,
        startRot: spawnRot,
        targetX: finalX,
        targetY: finalY,
        settled: false,
        data: data,
        origColor: color.clone(),   // used by depth-fade to lerp back to original
        maxRow: Math.max.apply(null, data.cells.map(function(c) {{ return c[1]; }})),
        // Impact shake state
        shakeX: 0, shakeY: 0, shakeRot: 0,
        velX: 0, velY: 0, velRot: 0,
        // Solid→wireframe fade (-1 = not started yet)
        fadeStartFrame: -1,
    }};

    gridGroup.add(group);
    blockGroups.push(group);
    return group;
}}

// =============================================================
//  HUD
// =============================================================
function updateHUD(data) {{
    document.getElementById('miles').textContent =
        Math.round(data.cumMiles);
    var pct = Math.min(data.cumMiles / TARGET * 100, 100);
    document.getElementById('miles-bar').style.width = pct + '%';
    document.getElementById('miles-progress').textContent =
        Math.round(data.cumMiles) + ' mi';
    document.getElementById('counter').textContent =
        blockIdx + ' / ' + TOTAL_ACT;
    document.getElementById('month').textContent =
        data.month.toUpperCase();

    if (FIRST_DATE && data.isoDate) {{
        var first = new Date(FIRST_DATE);
        var curr = new Date(data.isoDate);
        if (!isNaN(curr.getTime())) {{
            var dd = Math.floor((curr - first) / 86400000);
            var rem = Math.max(365 - dd, 0);
            var u = 1 - rem / 365;
            var r = Math.round(21 + u * 162);
            var g = Math.round(101 - u * 80);
            var b = Math.round(192 - u * 160);
            var bc = 'rgb('+r+','+g+','+b+')';
            document.getElementById('year-bar').style.width =
                (rem / 365 * 100) + '%';
            document.getElementById('year-bar').style.background = bc;
            document.getElementById('year-label').style.color = bc;
            document.getElementById('days-left').textContent =
                rem + ' days left';
        }}
    }}
}}

// =============================================================
//  DROP ANIMATION (frame-based)
//
//  Phase 1 (0-30%):   Pure vertical drop at spawn X column
//  Phase 2 (30-60%):  Slide to target X + unwind rotation (mid-fall)
//  Phase 3 (60-100%): Already aligned, just vertical descent to slot in
//  Bounce at 93-100%
// =============================================================
function updateDrops() {{
    for (var i = 0; i < blockGroups.length; i++) {{
        var g = blockGroups[i];
        var u = g.userData;
        if (u.settled) continue;

        var age = globalFrame - u.birthFrame;
        var t = Math.min(age / DROP_FRAMES, 1);

        // --- Y motion: ease-IN — accelerates all the way, hard stop at t=1 ---
        var tY = Math.pow(t, 2.4);

        // --- X motion: hold until 58%, slide 58-82%, done ---
        // (with t^2.4 ease-in, t=0.58 ≈ 30% down, t=0.82 ≈ 65% down)
        var tX;
        if (t < 0.58) {{
            tX = 0;
        }} else if (t < 0.82) {{
            tX = (t - 0.58) / 0.24;
            tX = tX * tX * (3 - 2 * tX);  // smoothstep
        }} else {{
            tX = 1;
        }}

        // --- Rotation: unwind 55-80% ---
        var tR;
        if (t < 0.55) {{
            tR = 0;
        }} else if (t < 0.80) {{
            tR = (t - 0.55) / 0.25;
            tR = tR * tR * (3 - 2 * tR);  // smoothstep
        }} else {{
            tR = 1;
        }}

        g.position.x = u.startX + (u.targetX - u.startX) * tX;
        g.position.y = u.startY + (u.targetY - u.startY) * tY;
        g.rotation.z = u.startRot * (1 - tR);

        // Opacity: fade in to SOLID brightness (edges only; fullWire stays hidden)
        var alpha = Math.min(t * 4, 1);
        g.children.forEach(function(ch) {{
            if (ch.isLineSegments) {{
                if (ch.userData.wireType === 'full') return; // fullWire hidden until flash
                ch.material.opacity = WIRE_SOLID * alpha;
            }} else if (ch.isMesh) {{
                ch.material.opacity = FACE_SOLID * alpha;
                ch.material.emissiveIntensity = EMIS_SOLID;
                if (alpha > 0.8) ch.material.depthWrite = true;
            }}
        }});

        if (t >= 1) {{
            u.settled = true;
            g.position.set(u.targetX, u.targetY, 0);
            g.rotation.z = 0;
            g.children.forEach(function(ch) {{
                if (ch.isLineSegments) {{
                    if (ch.userData.wireType === 'full') return;
                    ch.material.opacity = WIRE_SOLID;
                }} else if (ch.isMesh) {{
                    ch.material.opacity = FACE_SOLID;
                    ch.material.emissiveIntensity = EMIS_SOLID;
                    ch.material.depthWrite = true;
                }}
            }});
            // Trigger impact on nearby settled blocks
            if (IMPACT > 0) triggerImpact(u.targetX, u.targetY, u.data.miles);
            // Check if this block completes any rows
            checkRowCompletion(i);
            // Update HUD when block LANDS (not on spawn) so miles starts at 0
            updateHUD(u.data);
        }}
    }}
}}

// =============================================================
//  IMPACT SYSTEM  (damped spring physics)
//
//  On landing, nearby blocks receive a velocity impulse pushing
//  them AWAY from the impact point.  A spring force then pulls
//  them back toward their rest position, with damping so they
//  overshoot, oscillate, and settle.
// =============================================================
function triggerImpact(hitX, hitY, mass) {{
    var radius = IMPACT_RADIUS * CELL;
    // Heavier blocks (more miles) = bigger impact
    var strength = IMPACT * (0.6 + mass * 0.15);

    for (var i = 0; i < blockGroups.length; i++) {{
        var g = blockGroups[i];
        var u = g.userData;
        if (!u.settled) continue;

        var dx = u.targetX - hitX;
        var dy = u.targetY - hitY;
        var dist = Math.sqrt(dx * dx + dy * dy);

        if (dist < 0.01 || dist > radius) continue;

        // Force falls off with distance (linear, not quadratic — more spread)
        var falloff = 1 - (dist / radius);

        // Direction: push AWAY from impact point
        var nx = dx / dist;
        var ny = dy / dist;

        // Impulse velocity (pixels per frame)
        var impulse = strength * falloff * CELL * 0.18;

        // Add velocity — this is the "hit"
        u.velX += nx * impulse;
        u.velY += ny * impulse;
        // Rotational impulse — perpendicular to push direction for tumble feel
        u.velRot += (nx > 0 ? 1 : -1) * falloff * strength * 0.025;
    }}
}}

function updateShake() {{
    for (var i = 0; i < blockGroups.length; i++) {{
        var g = blockGroups[i];
        var u = g.userData;
        if (!u.settled) continue;

        // Skip if totally at rest
        var moving = Math.abs(u.shakeX) > 0.005 ||
                     Math.abs(u.shakeY) > 0.005 ||
                     Math.abs(u.velX) > 0.005 ||
                     Math.abs(u.velY) > 0.005 ||
                     Math.abs(u.shakeRot) > 0.0005 ||
                     Math.abs(u.velRot) > 0.0005;
        if (!moving) continue;

        // Spring force: pulls displacement back toward 0
        var springX = -u.shakeX * IMPACT_SPRING;
        var springY = -u.shakeY * IMPACT_SPRING;
        var springR = -u.shakeRot * IMPACT_SPRING;

        // Accelerate
        u.velX += springX;
        u.velY += springY;
        u.velRot += springR;

        // Dampen velocity
        u.velX *= IMPACT_DAMPING;
        u.velY *= IMPACT_DAMPING;
        u.velRot *= IMPACT_DAMPING;

        // Integrate position
        u.shakeX += u.velX;
        u.shakeY += u.velY;
        u.shakeRot += u.velRot;

        // Apply to visual position
        g.position.x = u.targetX + u.shakeX;
        g.position.y = u.targetY + u.shakeY;
        g.rotation.z = u.shakeRot;

        // Snap to rest when energy is negligible
        var energy = u.shakeX * u.shakeX + u.shakeY * u.shakeY +
                     u.velX * u.velX + u.velY * u.velY;
        if (energy < 0.0001) {{
            u.shakeX = u.shakeY = u.shakeRot = 0;
            u.velX = u.velY = u.velRot = 0;
            g.position.set(u.targetX, u.targetY, 0);
            g.rotation.z = 0;
        }}
    }}
}}

// =============================================================
//  ROW COMPLETION + SOLID→WIREFRAME FADE
//  When a block settles, check if it completed any row.
//  If so, all blocks touching that row start fading to wireframe.
// =============================================================
function checkRowCompletion(blockIndex) {{
    var data = blockGroups[blockIndex].userData.data;
    if (!data.rows) return;

    for (var r = 0; r < data.rows.length; r++) {{
        var row = data.rows[r];
        var key = String(row);
        if (rowCompleted[key]) continue;

        // Is this the block that completes this row?
        var completer = ROW_COMPLETE[key];
        if (completer !== undefined && completer === blockIndex) {{
            rowCompleted[key] = true;
            // Start fading all blocks that touch this row
            for (var i = 0; i < blockGroups.length; i++) {{
                var bu = blockGroups[i].userData;
                if (!bu.settled || bu.fadeStartFrame >= 0) continue;
                var bd = bu.data;
                if (bd.rows && bd.rows.indexOf(row) >= 0) {{
                    bu.fadeStartFrame = globalFrame;
                }}
            }}
        }}
    }}
}}

function updateFades() {{
    for (var i = 0; i < blockGroups.length; i++) {{
        var g = blockGroups[i];
        var u = g.userData;
        if (u.fadeStartFrame < 0) continue;

        var age = globalFrame - u.fadeStartFrame;
        var t = Math.min(age / FADE_FRAMES, 1);
        // Smooth ease
        var e = t * t * (3 - 2 * t);

        // Lerp from SOLID to WIRE
        var faceOp = FACE_SOLID + (FACE_WIRE - FACE_SOLID) * e;
        var wireOp = WIRE_SOLID + (WIRE_WIRE - WIRE_SOLID) * e;
        var emisI  = EMIS_SOLID + (EMIS_WIRE - EMIS_SOLID) * e;
        // Transition from solid to wireframe look
        var metal = 0.2 * (1 - e);     // 0.2 → 0
        var rough = 0.35 + 0.5 * e;    // 0.35 → 0.85

        g.children.forEach(function(ch) {{
            if (ch.isLineSegments) {{
                if (ch.userData.wireType === 'full') return; // managed by updateDepthFade
                ch.material.opacity = wireOp;
            }} else if (ch.isMesh) {{
                ch.material.opacity = faceOp;
                ch.material.emissiveIntensity = emisI;
                ch.material.metalness = metal;
                ch.material.roughness = rough;
                ch.material.depthWrite = e < 0.5;
            }}
        }});
    }}
}}

// =============================================================
//  DEPTH FADE  —  gradual grey as blocks are buried
//
//  Finds the current top-of-stack row.  Each settled block is
//  greyed toward DEPTH_GREY proportional to how many rows below
//  the surface it sits (0 = surface = full colour,
//  DEPTH_GREY_ROWS = mid-grey).
//
//  END FLASH: the last 15 frames of the sequence snap all colours
//  back to full saturation for a half-second payoff.
// =============================================================
var _allSpawnedFrame = -1;   // frame when last block was spawned
var END_FLASH_DELAY  = 55;   // frames after last spawn before flash
var END_FLASH_RAMP   = 12;   // frames to ramp up
var END_FLASH_HOLD   = 45;   // frames at full brightness (~1.5s hold)
var END_FLASH_RAMPDN = 10;   // frames to ramp down
var END_FLASH_DUR    = END_FLASH_RAMP + END_FLASH_HOLD + END_FLASH_RAMPDN;
var _tmpCol = new THREE.Color();
var _SMILEY_FACE = new THREE.Color(0xFFD600);   // bold emoji yellow
var _SMILEY_FEAT = new THREE.Color(0x3a2000);   // dark chocolate for eyes/mouth
var _SMILEY_OFF  = new THREE.Color(0x111111);   // near-black for non-face blocks

function updateDepthFade() {{
    // Find highest occupied row in the current stack
    var topRow = -1;
    for (var i = 0; i < blockGroups.length; i++) {{
        var u = blockGroups[i].userData;
        if (u.settled && u.maxRow > topRow) topRow = u.maxRow;
    }}
    if (topRow < 0) return;

    // Track when all blocks have been spawned
    if (blockIdx >= BLOCKS.length && _allSpawnedFrame < 0)
        _allSpawnedFrame = globalFrame;

    // Compute end-flash strength [0,1]  (ramp up → hold → ramp down)
    var flashT = 0;
    if (_allSpawnedFrame >= 0) {{
        var fs = _allSpawnedFrame + END_FLASH_DELAY;
        var age = globalFrame - fs;
        if (age >= 0 && age < END_FLASH_DUR) {{
            if (age < END_FLASH_RAMP)
                flashT = age / END_FLASH_RAMP;
            else if (age < END_FLASH_RAMP + END_FLASH_HOLD)
                flashT = 1;
            else
                flashT = 1 - (age - END_FLASH_RAMP - END_FLASH_HOLD) / END_FLASH_RAMPDN;
        }}
    }}
    var inFlash = flashT > 0;

    for (var i = 0; i < blockGroups.length; i++) {{
        var g = blockGroups[i];
        var u = g.userData;
        if (!u.settled || !u.origColor) continue;

        var depth  = topRow - u.maxRow;
        var greyT  = Math.max(0, Math.min(1, depth / DEPTH_GREY_ROWS));
        greyT     *= (1 - flashT);

        _tmpCol.copy(u.origColor).lerp(DEPTH_GREY, greyT);

        var flashWireOp = inFlash ? Math.min(1, WIRE_SOLID + (1.0 - WIRE_SOLID) * flashT) : -1;

        g.children.forEach(function(ch) {{
            var gc = ch.userData.gridCell;
            var smileyType = gc ? (SMILEY[gc.col + '_' + gc.row] || 0) : 0;

            // During flash, determine per-cell colour from smiley map
            var cellCol;
            if (inFlash) {{
                if (smileyType === 1) {{
                    // Face pixel: lerp from original colour to emoji yellow
                    cellCol = _tmpCol.clone().lerp(_SMILEY_FACE, flashT);
                }} else if (smileyType === 2) {{
                    // Feature pixel (eyes/mouth): go dark
                    cellCol = _tmpCol.clone().lerp(_SMILEY_FEAT, flashT);
                }} else {{
                    // Outside face: lerp fully to near-black so face pops
                    cellCol = _tmpCol.clone().lerp(_SMILEY_OFF, flashT);
                }}
            }} else {{
                cellCol = _tmpCol;
            }}

            if (!ch.isLineSegments) {{
                ch.material.color.copy(cellCol);
                if (u.fadeStartFrame < 0) {{
                    ch.material.emissive.copy(cellCol);
                    var emisMult = inFlash && smileyType === 1
                        ? 1 + flashT * 2.0
                        : (1 - greyT * 0.85);
                    ch.material.emissiveIntensity = EMIS_SOLID * emisMult;
                    if (inFlash) ch.material.opacity = smileyType === 2
                        ? FACE_SOLID * (1 - flashT * 0.6)
                        : smileyType === 1
                            ? FACE_SOLID * (0.6 + flashT * 0.7)
                            : FACE_SOLID * (1 - flashT * 0.75);  // non-face: fade out
                }}
                return;
            }}
            var wt = ch.userData.wireType;
            if (wt === 'full') {{
                ch.visible = inFlash && smileyType !== 0;
                if (inFlash && smileyType !== 0) {{
                    ch.material.color.copy(cellCol);
                    ch.material.opacity = flashT * (smileyType === 2 ? 0.3 : 0.95);
                }}
            }} else {{
                ch.visible = !inFlash;
                ch.material.color.copy(cellCol);
            }}
        }});
    }}
}}

// =============================================================
//  SWEEP LIGHT ANIMATION
//  Slowly sweeps left to right and back, behind the camera plane
// =============================================================
function updateSweepLight() {{
    if (!sweepLight) return;
    // Swing based on how many blocks have been placed
    // Full L-R-L cycle every 16 blocks
    var phase = (blockIdx % 16) / 16;
    // Smooth sine swing
    var t = Math.sin(phase * Math.PI * 2) * 0.5 + 0.5;
    var sweepRange = GRID_PX_W * 1.2;
    var baseX = WORLD_GRID_LEFT - GRID_PX_W * 0.1;
    sweepLight.position.x = baseX + t * sweepRange;
    // Gentle Y variation
    sweepLight.position.y = 300 + Math.sin(phase * Math.PI) * 150;
    // Z stays fixed behind camera
    sweepLight.position.z = 850;
}}

// =============================================================
//  MAIN LOOP (preview mode)
// =============================================================
var spawnAccum = 0;

function tick() {{
    requestAnimationFrame(tick);
    if (renderMode) return;

    // ── INTRO PHASE ──────────────────────────────────────────
    if (globalFrame < INTRO_FRAMES) {{
        if (playing) globalFrame++;
        updateIntroCam(globalFrame);
        updateSweepLight();
        renderer.render(scene, camera);
        return;
    }}

    // ── FIRST FRAME OF MAIN ANIMATION ────────────────────────
    if (!introDone) {{
        introDone = true;
        camera = orthoCamera;
        Object.keys(hud3D).forEach(function(k) {{ hud3D[k].visible = false; }});
        document.getElementById('hud').style.opacity = '1';
    }}

    // Post-intro overlay: fade from black to clear over 30 frames
    var fadeEl = document.getElementById('intro-fade');
    if (fadeEl) {{
        var pf = globalFrame - INTRO_FRAMES;
        fadeEl.style.opacity = pf < 30 ? String(1 - pf / 30) : '0';
    }}

    // ── BLOCK SPAWNING ────────────────────────────────────────
    if (playing) {{
        globalFrame++;
        spawnAccum += speed;
        while (spawnAccum >= SPAWN_INTERVAL && blockIdx < BLOCKS.length) {{
            createPiece(BLOCKS[blockIdx], globalFrame);
            blockIdx++;
            spawnAccum -= SPAWN_INTERVAL;
        }}
    }}

    updateDrops();
    updateShake();
    updateFades();
    updateDepthFade();
    updateSweepLight();
    renderer.render(scene, camera);
}}

// =============================================================
//  RENDER MODE  (advanceFrame for video capture)
//
//  Frames 0 – INTRO_FRAMES-1  : intro camera flyover (no blocks)
//  Frames INTRO_FRAMES+        : main block animation
// =============================================================
var renderBlockIdx = 0;
var renderSpawnAccum = 0;

window.advanceFrame = function(frameNum, totalFrames) {{
    // Guard: Three.js might not have loaded yet in headless browser
    if (typeof THREE === 'undefined') return;
    if (!scene) init();
    if (!renderMode) {{ renderMode = true; playing = false; }}
    globalFrame = frameNum;

    // ── INTRO PHASE ──────────────────────────────────────────
    if (frameNum < INTRO_FRAMES) {{
        updateIntroCam(frameNum);
        updateSweepLight();
        renderer.render(scene, camera);
        return;
    }}

    // ── FIRST FRAME OF MAIN ANIMATION ────────────────────────
    if (!introDone) {{
        introDone = true;
        camera = orthoCamera;
        Object.keys(hud3D).forEach(function(k) {{ hud3D[k].visible = false; }});
        document.getElementById('hud').style.opacity = '1';
    }}

    // Post-intro overlay: fade from black to clear over 30 frames
    var fadeEl = document.getElementById('intro-fade');
    if (fadeEl) {{
        var pf = frameNum - INTRO_FRAMES;
        fadeEl.style.opacity = pf < 30 ? String(1 - pf / 30) : '0';
    }}

    // ── MAIN ANIMATION (offset by INTRO_FRAMES) ───────────────
    var mainFrame = frameNum - INTRO_FRAMES;
    var endPad = 90;
    var activeFrames = Math.max(1, (totalFrames - INTRO_FRAMES) - endPad);
    var framesPerSpawn = Math.max(1, activeFrames / BLOCKS.length);
    var targetCount = Math.min(
        Math.floor(mainFrame / framesPerSpawn) + 1,
        BLOCKS.length
    );

    // Spawn any new blocks — always with birthFrame = NOW
    while (renderBlockIdx < targetCount) {{
        createPiece(BLOCKS[renderBlockIdx], frameNum);
        renderBlockIdx++;
    }}
    blockIdx = renderBlockIdx;

    updateDrops();
    updateShake();
    updateFades();
    updateDepthFade();
    updateSweepLight();
    renderer.render(scene, camera);
}};

// =============================================================
//  KEYBOARD
// =============================================================
function onKey(e) {{
    if (e.code === 'Space') {{
        e.preventDefault();
        playing = !playing;
    }} else if (e.code === 'KeyR') {{
        for (var i = blockGroups.length - 1; i >= 0; i--)
            gridGroup.remove(blockGroups[i]);
        blockGroups = []; blockIdx = 0; playing = false;
        globalFrame = 0; spawnAccum = 0;
        document.getElementById('miles').textContent = '0';
        document.getElementById('miles-bar').style.width = '0%';
        document.getElementById('miles-progress').textContent = '0 mi';
        document.getElementById('counter').textContent = '0 / ' + TOTAL_ACT;
    }} else if (e.code === 'Equal' || e.code === 'NumpadAdd') {{
        speed = Math.min(speed + 1, 20);
    }} else if (e.code === 'Minus' || e.code === 'NumpadSubtract') {{
        speed = Math.max(speed - 1, 1);
    }}
}}

// =============================================================
// Wait for Three.js to load before initialising
function tryInit() {{
    if (typeof THREE !== 'undefined') {{
        init();
        setTimeout(function() {{ if (!renderMode) playing = true; }}, 800);
    }} else {{
        setTimeout(tryInit, 50);
    }}
}}
tryInit();
</script>
</body>
</html>'''

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f"\nSaved: {out_path}")
    print(f"  Grid: {grid_w}x{grid_h}, cell={cell_px:.1f}px")
    print(f"  Screen zone: Y {grid_top:.0f}-{grid_bottom:.0f}px "
          f"({grid_px_h:.0f}px tall)")
    print(f"  Blocks: {len(pieces)}, cells: {total_rounded}")


# ==================================================================
#  DUMMY PADDING
#  Appends fake 6-mile walks (then a remainder) to reach `target`.
#  Dummies are dated one day apart from the last real activity.
# ==================================================================
def pad_to_target(acts, target):
    real_total = sum(a['distance_miles'] for a in acts)
    shortfall = target - real_total
    if shortfall <= 0:
        return acts

    from datetime import timedelta
    last_date = datetime.today()

    dummy_acts = []
    remaining = shortfall
    day = 1
    while remaining > 0.05:
        dist = 6.0 if remaining >= 6.0 else round(remaining, 2)
        dt = last_date + timedelta(days=day)
        dummy_acts.append({
            'date': dt.isoformat(),
            'date_display': dt.strftime('%b %d, %Y') + ' *',
            'month_display': dt.strftime('%b %Y'),
            'distance_miles': dist,
            'activity_type': 'walking',
            'cumulative_miles': 0,   # recalculated below
        })
        remaining -= dist
        day += 1

    all_acts = acts + dummy_acts
    tot = 0
    for a in all_acts:
        tot += a['distance_miles']
        a['cumulative_miles'] = round(tot, 2)

    print(f"\nPadded {len(dummy_acts)} dummy walk(s) to reach {target} mi "
          f"(real: {real_total:.1f} mi, shortfall: {shortfall:.1f} mi)")
    for a in dummy_acts:
        print(f"  {a['date_display']}: {a['distance_miles']:.1f} mi")
    return all_acts


# ==================================================================
def main():
    parser = argparse.ArgumentParser(
        description='Generate 3D Tetris visualization from GPX files')
    DEFAULT_GPX = r'D:\dev\activity-visualisation\activities'
    parser.add_argument('gpx_folder', nargs='?', default=DEFAULT_GPX)
    parser.add_argument('--output', '-o',
                        default='tetris_visualization.html')
    parser.add_argument('--target', '-t', type=float, default=1000)
    parser.add_argument('--include-biking', action='store_true')
    parser.add_argument('--start-date', default='2025-03-01')
    parser.add_argument('--chroma-key', action='store_true',
                        help='Use magenta background for chroma key compositing in CapCut')
    args = parser.parse_args()

    gpx_folder = args.gpx_folder
    if not gpx_folder or not os.path.isdir(gpx_folder):
        print(f'Error: Invalid folder: {gpx_folder}'); sys.exit(1)

    sd = datetime.strptime(args.start_date, '%Y-%m-%d')
    af = 'all' if args.include_biking else 'walking'

    print(f"Processing: {gpx_folder}")
    print(f"Filter: {af}, after {args.start_date}\n")

    acts = collect_activities(gpx_folder, sd, af)
    if not acts:
        print('No activities found!'); sys.exit(1)

    acts = pad_to_target(acts, int(args.target))
    rounded = smart_round(acts, int(args.target))
    total_cells = sum(rounded)

    # Adaptive grid sizing
    gw, gh, cpx = choose_grid(total_cells)

    # Zero-gap fill
    pieces, row_complete_at = boustrophedon_fill(rounded, gw, gh)

    generate_html(acts, pieces, rounded, gw, gh, cpx,
                  row_complete_at, args.output, args.target,
                  chroma_key=args.chroma_key)

    print(f"\nTo render: python render_to_video.py "
          f"{args.output} output.mp4")


if __name__ == '__main__':
    main()
