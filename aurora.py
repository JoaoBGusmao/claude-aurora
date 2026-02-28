#!/usr/bin/env python3
"""
Aurora Borealis — a terminal simulation of the northern lights.

Built by Claude, because someone said "this space is yours."

Controls:
  q / ESC    quit
  SPACE      pause / resume
  r          randomize palette
  w          toggle wind
  +/-        speed up / slow down
"""

import curses
import math
import random
import time
import signal
import sys

# ── Palettes ─────────────────────────────────────────────────────────────────

PALETTES = [
    {
        "name": "Northern Classic",
        "colors": [
            (0, 20, 0),
            (0, 40, 10),
            (0, 80, 30),
            (20, 140, 60),
            (50, 200, 100),
            (100, 255, 150),
            (180, 255, 200),
        ],
    },
    {
        "name": "Violet Storm",
        "colors": [
            (20, 0, 30),
            (40, 0, 60),
            (80, 10, 120),
            (140, 30, 180),
            (180, 60, 220),
            (200, 120, 255),
            (230, 180, 255),
        ],
    },
    {
        "name": "Solar Fire",
        "colors": [
            (30, 0, 0),
            (60, 10, 0),
            (120, 30, 0),
            (180, 60, 10),
            (220, 100, 20),
            (255, 160, 50),
            (255, 220, 120),
        ],
    },
    {
        "name": "Ice Veil",
        "colors": [
            (0, 10, 30),
            (0, 20, 60),
            (0, 50, 120),
            (10, 80, 180),
            (30, 130, 220),
            (80, 180, 255),
            (160, 220, 255),
        ],
    },
    {
        "name": "Borealis Dream",
        "colors": [
            (0, 20, 20),
            (0, 60, 40),
            (20, 120, 80),
            (60, 140, 120),
            (100, 100, 160),
            (160, 80, 200),
            (220, 140, 255),
        ],
    },
]

# ── Characters ────────────────────────────────────────────────────────────────

AURORA_CHARS = [" ", ".", "·", "∙", "░", "▒", "▓", "█"]
STAR_CHARS = ["·", "∗", "✦", "⋆", "✧"]
WATER_CHARS = ["~", "≈", "∼", "~"]

# ── Layout constants (normalized 0..1) ────────────────────────────────────────

SKY_TOP = 0.0
AURORA_CENTER_MIN = 0.15
AURORA_CENTER_MAX = 0.35
AURORA_FADE_END = 0.50       # aurora fully gone by here
MOUNTAIN_BASE = 0.62         # valleys sit here
MOUNTAIN_PEAK_MIN = 0.48     # tallest peaks reach here
LAKE_TOP = 0.78              # lake starts here (below mountains)
LAKE_BOTTOM = 1.0

# ── Noise ─────────────────────────────────────────────────────────────────────


def smoothstep(edge0, edge1, x):
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3 - 2 * t)


class PerlinLayer:
    def __init__(self, resolution=8, amplitude=1.0, speed=1.0):
        self.resolution = resolution
        self.amplitude = amplitude
        self.speed = speed
        self.gradients = [random.uniform(-1, 1) for _ in range(resolution + 2)]
        self.offset = random.uniform(0, 100)

    def sample(self, x, t):
        x = (x + self.offset + t * self.speed) % self.resolution
        x0 = int(x) % self.resolution
        x1 = (x0 + 1) % self.resolution
        dx = x - int(x)
        g0 = self.gradients[x0] * dx
        g1 = self.gradients[x1] * (dx - 1)
        u = smoothstep(0, 1, dx)
        return (g0 * (1 - u) + g1 * u) * self.amplitude


# ── Aurora ────────────────────────────────────────────────────────────────────


class AuroraCurtain:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.layers = [
            PerlinLayer(resolution=random.randint(4, 8), amplitude=0.6, speed=random.uniform(0.02, 0.06)),
            PerlinLayer(resolution=random.randint(8, 16), amplitude=0.3, speed=random.uniform(0.04, 0.10)),
            PerlinLayer(resolution=random.randint(16, 32), amplitude=0.1, speed=random.uniform(0.08, 0.15)),
        ]
        self.vertical_center = random.uniform(AURORA_CENTER_MIN, AURORA_CENTER_MAX)
        self.vertical_spread = random.uniform(0.10, 0.22)  # wider curtains
        self.intensity = random.uniform(0.35, 0.75)
        self.phase = random.uniform(0, math.tau)

    def sample(self, x, y, t):
        nx = x / self.width
        ny = y / self.height

        # Hard cutoff: no aurora below the fade line
        if ny > AURORA_FADE_END:
            return 0.0

        displacement = sum(layer.sample(nx * layer.resolution, t) for layer in self.layers)

        center = self.vertical_center + displacement * 0.12
        center += math.sin(t * 0.3 + self.phase) * 0.04
        dist = abs(ny - center) / self.vertical_spread

        # Steeper Gaussian falloff for thinner curtains
        intensity = math.exp(-dist * dist * 3.5) * self.intensity

        # Shimmer
        shimmer = 0.8 + 0.2 * math.sin(t * 2.0 + nx * 12 + self.phase)
        intensity *= shimmer

        # Slow pulse
        pulse = 0.75 + 0.25 * math.sin(t * 0.4 + self.phase)
        intensity *= pulse

        # Fade near the bottom of the aurora zone
        if ny > AURORA_FADE_END - 0.15:
            fade = 1.0 - (ny - (AURORA_FADE_END - 0.15)) / 0.15
            intensity *= max(0, fade)

        return max(0.0, min(1.0, intensity))


# ── Stars ─────────────────────────────────────────────────────────────────────


class StarField:
    def __init__(self, width, height, density=0.003):
        self.stars = []
        sky_limit = int(height * LAKE_TOP)  # stars only above the lake
        num_stars = int(width * sky_limit * density)
        for _ in range(num_stars):
            self.stars.append({
                "x": random.randint(0, width - 1),
                "y": random.randint(0, sky_limit),
                "brightness": random.uniform(0.3, 1.0),
                "twinkle_speed": random.uniform(0.5, 3.0),
                "twinkle_phase": random.uniform(0, math.tau),
                "char": random.choice(STAR_CHARS),
            })

    def get_visible(self, t):
        visible = []
        for s in self.stars:
            b = s["brightness"] * (0.5 + 0.5 * math.sin(t * s["twinkle_speed"] + s["twinkle_phase"]))
            if b > 0.3:
                visible.append((s["x"], s["y"], b, s["char"]))
        return visible


# ── Mountains ─────────────────────────────────────────────────────────────────


class MountainSilhouette:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.profile = self._generate(width)

    def _generate(self, width):
        """Generate normalized profile values [MOUNTAIN_PEAK_MIN .. MOUNTAIN_BASE]."""
        raw = [0.0] * width
        for _ in range(6):
            freq = random.uniform(0.003, 0.04)
            amp = random.uniform(0.3, 1.0)
            phase = random.uniform(0, math.tau)
            for x in range(width):
                raw[x] += amp * math.sin(x * freq + phase)

        # Sharp peaks
        for _ in range(random.randint(3, 7)):
            px = random.randint(0, width - 1)
            ph = random.uniform(0.5, 2.0)
            pw = random.randint(15, 60)
            for x in range(max(0, px - pw), min(width, px + pw)):
                d = abs(x - px) / pw
                raw[x] += ph * max(0, 1 - d * d)

        # Normalize to layout range
        lo, hi = min(raw), max(raw)
        rng = hi - lo if hi > lo else 1
        profile = [0.0] * width
        for x in range(width):
            normalized = (raw[x] - lo) / rng  # 0..1 where 1 = tallest
            profile[x] = MOUNTAIN_BASE - normalized * (MOUNTAIN_BASE - MOUNTAIN_PEAK_MIN)

        # Smooth the profile to avoid jagged single-pixel spikes
        smoothed = [0.0] * width
        for x in range(width):
            total = 0.0
            count = 0
            for dx in range(-2, 3):
                nx = max(0, min(width - 1, x + dx))
                total += profile[nx]
                count += 1
            smoothed[x] = total / count
        return smoothed

    def is_mountain(self, x, y):
        if x < 0 or x >= self.width:
            return False
        ny = y / self.height
        return self.profile[x] <= ny <= LAKE_TOP

    def top_at(self, x):
        """Return the normalized y where the mountain starts at column x."""
        if x < 0 or x >= self.width:
            return MOUNTAIN_BASE
        return self.profile[x]


# ── Shooting stars ────────────────────────────────────────────────────────────


class ShootingStar:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.active = False
        self.x = self.y = self.vx = self.vy = 0
        self.life = self.max_life = 0
        self.trail = []
        self.next_spawn = random.uniform(3.0, 12.0)
        self.timer = 0.0

    def update(self, dt):
        self.timer += dt
        if not self.active:
            if self.timer >= self.next_spawn:
                self._spawn()
            return

        self.life -= dt
        if self.life <= 0 or self.x < 0 or self.x >= self.width or self.y < 0 or self.y >= self.height * 0.5:
            self.active = False
            self.trail.clear()
            self.next_spawn = random.uniform(4.0, 15.0)
            self.timer = 0.0
            return

        self.trail.append((self.x, self.y))
        if len(self.trail) > 6:
            self.trail.pop(0)
        self.x += self.vx * dt
        self.y += self.vy * dt

    def _spawn(self):
        self.active = True
        self.x = random.uniform(self.width * 0.1, self.width * 0.9)
        self.y = random.uniform(0, self.height * 0.25)
        angle = random.uniform(0.3, 1.0)
        speed = random.uniform(60, 120)
        direction = random.choice([-1, 1])
        self.vx = math.cos(angle) * speed * direction
        self.vy = math.sin(angle) * speed
        self.max_life = random.uniform(0.3, 0.8)
        self.life = self.max_life
        self.trail.clear()

    def get_points(self):
        if not self.active:
            return []
        points = []
        for i, (tx, ty) in enumerate(self.trail):
            brightness = (i + 1) / (len(self.trail) + 1) * 0.6
            points.append((int(tx), int(ty), brightness))
        head_brightness = min(1.0, self.life / self.max_life + 0.5)
        points.append((int(self.x), int(self.y), head_brightness))
        return points


# ── Lake ──────────────────────────────────────────────────────────────────────


class LakeReflection:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.ripple_layers = [
            {"freq": random.uniform(0.05, 0.15), "amp": random.uniform(0.5, 1.5), "speed": random.uniform(0.3, 0.8)}
            for _ in range(3)
        ]

    def is_lake(self, x, y):
        return (y / self.height) >= LAKE_TOP

    def sample(self, x, y, t, aurora_intensity, palette_colors, color_mgr):
        ny = y / self.height
        if ny < LAKE_TOP:
            return None

        lake_depth = (ny - LAKE_TOP) / (LAKE_BOTTOM - LAKE_TOP)

        # Ripple distortion
        ripple = 0
        for layer in self.ripple_layers:
            ripple += layer["amp"] * math.sin(x * layer["freq"] + t * layer["speed"])

        # Reflected aurora (dimmed, but visible)
        reflected = aurora_intensity * 0.5 * (1 - lake_depth * 0.6)

        if reflected < 0.02:
            return None

        # Character
        ripple_phase = math.sin(x * 0.08 + t * 0.4 + lake_depth * 4)
        if ripple_phase > 0.3:
            char = "~"
        elif ripple_phase > -0.3:
            char = "≈"
        else:
            char = "∼"

        # Color: aurora tint shifted toward dark blue
        r, g, b = color_mgr.lerp_color(palette_colors, min(1.0, reflected * 2.5))
        r = int(r * 0.25)
        g = int(g * 0.35 + 8)
        b = int(min(255, b * 0.5 + 40))

        return (char, r, g, b, reflected)


# ── Color management ──────────────────────────────────────────────────────────


class ColorManager:
    BG_COLOR_ID = 16  # reserved for opaque background

    def __init__(self):
        self.pair_cache = {}
        self.next_pair = 1
        self.palette_idx = 0
        self.bg_pair = 0  # fallback

    def init_colors(self):
        curses.start_color()
        curses.use_default_colors()

        if curses.COLORS >= 256:
            try:
                curses.init_color(self.BG_COLOR_ID, 15, 15, 25)
            except curses.error:
                pass

    def get_bg_pair(self):
        """Get (or create) a pair for the dark opaque background."""
        if self.bg_pair == 0:
            self.bg_pair = self.get_pair(4, 4, 8)
        return self.bg_pair

    def get_pair(self, r, g, b):
        r = (r // 16) * 16
        g = (g // 16) * 16
        b = (b // 16) * 16
        key = (r, g, b)
        if key in self.pair_cache:
            return self.pair_cache[key]

        if self.next_pair >= curses.COLOR_PAIRS - 1:
            return self._find_closest(r, g, b)

        color_id = self.next_pair + self.BG_COLOR_ID + 1
        if color_id < curses.COLORS:
            try:
                curses.init_color(color_id, int(r / 255 * 1000), int(g / 255 * 1000), int(b / 255 * 1000))
                curses.init_pair(self.next_pair, color_id, self.BG_COLOR_ID)
                self.pair_cache[key] = self.next_pair
                self.next_pair += 1
                return self.pair_cache[key]
            except curses.error:
                return 0
        return 0

    def _find_closest(self, r, g, b):
        best_pair = 0
        best_dist = float("inf")
        for (cr, cg, cb), pair in self.pair_cache.items():
            dist = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2
            if dist < best_dist:
                best_dist = dist
                best_pair = pair
        return best_pair

    def lerp_color(self, colors, t):
        t = max(0.0, min(1.0, t))
        n = len(colors) - 1
        idx = t * n
        i = int(idx)
        if i >= n:
            return colors[-1]
        f = idx - i
        r = int(colors[i][0] + (colors[i + 1][0] - colors[i][0]) * f)
        g = int(colors[i][1] + (colors[i + 1][1] - colors[i][1]) * f)
        b = int(colors[i][2] + (colors[i + 1][2] - colors[i][2]) * f)
        return (r, g, b)


# ── Main loop ─────────────────────────────────────────────────────────────────


def run(stdscr):
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.timeout(33)

    color_mgr = ColorManager()
    color_mgr.init_colors()

    has_true_color = curses.COLORS >= 256
    if not has_true_color:
        curses.init_pair(1, curses.COLOR_GREEN, curses.COLOR_BLACK)
        curses.init_pair(2, curses.COLOR_CYAN, curses.COLOR_BLACK)
        curses.init_pair(3, curses.COLOR_MAGENTA, curses.COLOR_BLACK)
        curses.init_pair(4, curses.COLOR_WHITE, curses.COLOR_BLACK)

    height, width = stdscr.getmaxyx()
    height -= 1
    width -= 1
    if width < 10 or height < 5:
        return

    def create_scene():
        nonlocal curtains, stars, mountains, lake, meteors, mtn_pair
        num_c = random.randint(2, 4)
        curtains = [AuroraCurtain(width, height) for _ in range(num_c)]
        stars = StarField(width, height)
        mountains = MountainSilhouette(width, height)
        lake = LakeReflection(width, height)
        meteors = [ShootingStar(width, height) for _ in range(2)]
        if has_true_color:
            mtn_pair = color_mgr.get_pair(10, 15, 10)
        else:
            mtn_pair = 0

    curtains = stars = mountains = lake = meteors = None
    mtn_pair = 0
    create_scene()

    t = 0.0
    dt = 0.033
    paused = False
    wind = True
    wind_offset = 0.0
    palette = PALETTES[color_mgr.palette_idx]

    # Render resolution (step > 1 for large terminals)
    x_step = max(1, width // 200)
    y_step = max(1, height // 60)

    while True:
        # ── Input ─────────────────────────────────────────────────────────
        try:
            key = stdscr.getch()
        except curses.error:
            key = -1

        if key in (ord("q"), ord("Q"), 27):
            break
        elif key == ord(" "):
            paused = not paused
        elif key == ord("r"):
            color_mgr.palette_idx = (color_mgr.palette_idx + 1) % len(PALETTES)
            palette = PALETTES[color_mgr.palette_idx]
            color_mgr.pair_cache.clear()
            color_mgr.next_pair = 1
            if has_true_color:
                mtn_pair = color_mgr.get_pair(10, 15, 10)
        elif key == ord("w"):
            wind = not wind
        elif key in (ord("+"), ord("=")):
            dt = min(0.1, dt + 0.005)
        elif key in (ord("-"), ord("_")):
            dt = max(0.005, dt - 0.005)

        if paused:
            time.sleep(0.05)
            continue

        # ── Update ────────────────────────────────────────────────────────
        t += dt
        if wind:
            wind_offset += 0.3 * dt
        for meteor in meteors:
            meteor.update(dt)

        # Resize
        new_h, new_w = stdscr.getmaxyx()
        new_h -= 1
        new_w -= 1
        if (new_h != height or new_w != width) and new_w > 10 and new_h > 5:
            height, width = new_h, new_w
            x_step = max(1, width // 200)
            y_step = max(1, height // 60)
            create_scene()
            stdscr.clear()

        # ── Render ────────────────────────────────────────────────────────
        try:
            mountain_top_y = int(MOUNTAIN_PEAK_MIN * height)
            lake_top_y = int(LAKE_TOP * height)

            # Fill entire screen with opaque dark background (fixes transparent terminals)
            if has_true_color:
                bg_attr = curses.color_pair(color_mgr.get_bg_pair())
                blank = " " * width
                for row in range(height):
                    try:
                        stdscr.addstr(row, 0, blank, bg_attr)
                    except curses.error:
                        pass
            else:
                stdscr.erase()

            # 1. Stars (in the sky portion only)
            for sx, sy, sb, sc in stars.get_visible(t):
                if 0 <= sy < mountain_top_y and 0 <= sx < width:
                    if has_true_color:
                        gray = int(sb * 180)
                        pair = color_mgr.get_pair(gray, gray, int(gray * 0.9))
                        stdscr.addch(sy, sx, sc, curses.color_pair(pair))
                    else:
                        stdscr.addch(sy, sx, sc, curses.color_pair(4) | curses.A_DIM)

            # 2. Aurora — smooth color gradient using █ as colored pixels
            aurora_end_y = int(AURORA_FADE_END * height)
            for y in range(0, aurora_end_y):  # every row for smooth vertical
                # Sample aurora at x_step intervals and fill horizontally
                for x in range(0, width, x_step):
                    total = 0.0
                    for curtain in curtains:
                        wx = x + wind_offset * width * 0.1
                        total += curtain.sample(wx, y, t)
                    total = min(1.0, total)

                    if total < 0.03:
                        continue

                    if has_true_color:
                        r, g, b = color_mgr.lerp_color(palette["colors"], total)
                        pair = color_mgr.get_pair(r, g, b)
                        attr = curses.color_pair(pair)
                        if total > 0.85:
                            attr |= curses.A_BOLD
                        # Use █ for all intensities — the color itself conveys brightness
                        char = "█"
                    else:
                        if total > 0.6:
                            attr = curses.color_pair(1) | curses.A_BOLD
                        elif total > 0.3:
                            attr = curses.color_pair(2)
                        else:
                            attr = curses.color_pair(3) | curses.A_DIM
                        char = "█" if total > 0.4 else "░" if total > 0.15 else "·"

                    for dx in range(x_step):
                        px = x + dx
                        if 0 <= px < width:
                            try:
                                stdscr.addch(y, px, char, attr)
                            except curses.error:
                                pass

            # 3. Shooting stars
            for meteor in meteors:
                for mx, my, mb in meteor.get_points():
                    if 0 <= my < mountain_top_y and 0 <= mx < width:
                        try:
                            if has_true_color:
                                gray = int(mb * 255)
                                pair = color_mgr.get_pair(gray, gray, int(gray * 0.85))
                                attr = curses.color_pair(pair)
                                if mb > 0.7:
                                    attr |= curses.A_BOLD
                                stdscr.addch(my, mx, "━" if mb > 0.5 else "─", attr)
                            else:
                                attr = curses.color_pair(4)
                                if mb > 0.7:
                                    attr |= curses.A_BOLD
                                stdscr.addch(my, mx, "-", attr)
                        except curses.error:
                            pass

            # 4. Mountains — solid dark silhouette
            if has_true_color:
                mtn_body = color_mgr.get_pair(12, 16, 12)
                mtn_ridge = color_mgr.get_pair(22, 28, 22)
            for x in range(width):
                mtn_top = int(mountains.top_at(x) * height)
                for y in range(mtn_top, lake_top_y):
                    if 0 <= y < height:
                        try:
                            if has_true_color:
                                # Ridge line slightly lighter, rest is solid dark
                                pair = mtn_ridge if y == mtn_top else mtn_body
                                stdscr.addch(y, x, "█", curses.color_pair(pair))
                            else:
                                stdscr.addch(y, x, "█", curses.A_DIM)
                        except curses.error:
                            pass

            # 5. Lake reflection
            for y in range(lake_top_y, height):
                for x in range(0, width, x_step):
                    # Mirror: compress lake range → aurora range
                    # Top of lake reflects bottom of aurora, bottom of lake reflects top
                    ny = y / height
                    lake_depth = (ny - LAKE_TOP) / (LAKE_BOTTOM - LAKE_TOP)  # 0..1
                    mirror_ny = AURORA_FADE_END - lake_depth * (AURORA_FADE_END - AURORA_CENTER_MIN)
                    mirror_y_px = max(0, int(mirror_ny * height))

                    total = 0.0
                    for curtain in curtains:
                        wx = x + wind_offset * width * 0.1
                        total += curtain.sample(wx, mirror_y_px, t)
                    total = min(1.0, total)

                    result = lake.sample(x, y, t, total, palette["colors"], color_mgr)
                    if result is None:
                        # Dark water
                        for dx in range(x_step):
                            px = x + dx
                            if 0 <= px < width:
                                try:
                                    if has_true_color:
                                        wp = color_mgr.get_pair(0, 4, 16)
                                        ripple_v = math.sin(px * 0.06 + t * 0.3 + y * 0.2)
                                        ch = "~" if ripple_v > 0 else " "
                                        stdscr.addch(y, px, ch, curses.color_pair(wp) | curses.A_DIM)
                                    else:
                                        stdscr.addch(y, px, " ")
                                except curses.error:
                                    pass
                        continue

                    char, r, g, b, brightness = result
                    if has_true_color:
                        pair = color_mgr.get_pair(r, g, b)
                        attr = curses.color_pair(pair)
                    else:
                        attr = curses.color_pair(2) | curses.A_DIM

                    for dx in range(x_step):
                        px = x + dx
                        if 0 <= px < width:
                            try:
                                stdscr.addch(y, px, char, attr)
                            except curses.error:
                                pass

            # 6. HUD
            hud = f" {palette['name']} │ [r]palette [w]wind:{'on' if wind else 'off'} [±]speed [space]pause [q]quit "
            hud = hud[: width - 1]
            try:
                stdscr.addstr(height, 0, hud, curses.A_DIM)
            except curses.error:
                pass

            stdscr.refresh()

        except curses.error:
            pass


def main():
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    try:
        curses.wrapper(run)
    except KeyboardInterrupt:
        pass
    finally:
        print("\n✧ The aurora fades into the arctic night. ✧\n")


if __name__ == "__main__":
    main()
