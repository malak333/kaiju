"""Builds L_NewYork: a compact waterfront, 4 blocks across and 6 deep, with docks to the south, a river on either side, and the city going on to the north.

Run make_city.py first. It builds the level again from nothing, losing changes made in the editor; move things here instead.
Metres. X is east and Y is south, so the harbour lies at large Y and the towers stand at small Y.
"""
import math
import os
import random
import sys
import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kaiju_tools import *

M = 100.0
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
CUBE = unreal.load_asset("/Engine/BasicShapes/Cube")
PLANE = unreal.load_asset("/Engine/BasicShapes/Plane")
dice = random.Random(1933)

BLOCK, AVENUE, STREET, WALK = (140, 80), 40, 30, 5
COLUMNS = [-270, -90, 90, 270]
ROWS = [-275, -165, -55, 55, 165, 275]
# Towers furthest from the water, low streets next to it: every street down to the docks shows the whole skyline.
PLAN = ["MTTT", "MTTM", "MMPM", "MMMM", "LLLL", "LLLL"]
WEST, EAST, NORTH, SHORE = -388, 392, -345, 437
# The island goes on this far to the north, where nobody can go.
FAR_NORTH = NORTH - 700
WATER = -2.0


def spawn(cls, x=0, y=0, z=0, pitch=0, yaw=0, label=None):
    actor = actors.spawn_actor_from_class(cls, unreal.Vector(x * M, y * M, z * M), unreal.Rotator(roll=0, pitch=pitch, yaw=yaw))
    if actor is None:
        raise RuntimeError(f"could not spawn {cls}")
    if label:
        actor.set_actor_label(label)
    return actor


def material(name):
    made = assets.load_asset(f"/Game/City/Materials/{name}")
    if made is None:
        raise RuntimeError(f"no material {name}")
    return made


def prop(name):
    made = assets.load_asset(f"/Game/City/Props/SM_{name}")
    if made is None:
        raise RuntimeError(f"no prop {name}")
    return made


def slab(label, x0, y0, x1, y1, top, thick, paint, solid=False, pitch=0.0, roll=0.0, hidden=False, profile="BlockAll"):
    actor = actors.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector((x0 + x1) / 2 * M, (y0 + y1) / 2 * M, (top - thick / 2) * M),
                                          unreal.Rotator(roll=roll, pitch=pitch, yaw=0))
    mesh = actor.static_mesh_component
    mesh.set_static_mesh(CUBE)
    if paint:
        mesh.set_material(0, material(paint))
    mesh.set_collision_profile_name(profile if solid else "NoCollision")
    mesh.set_editor_property("cast_shadow", not hidden and thick > 1)
    actor.set_actor_scale3d(unreal.Vector(x1 - x0, y1 - y0, thick))
    actor.set_actor_hidden_in_game(hidden)
    actor.set_actor_label(label)
    return actor


def thing(name, x, y, z=0, yaw=0, label=None):
    """Something that never moves and nobody touches."""
    actor = spawn(unreal.StaticMeshActor, x, y, z, yaw=yaw, label=label or name)
    mesh = actor.static_mesh_component
    mesh.set_static_mesh(prop(name))
    mesh.set_collision_profile_name("NoCollision")
    return actor


class Crowd:
    """Things that stand around many times."""

    def __init__(self):
        self.kinds = {}

    def add(self, name, x, y, z=0.0, yaw=0.0, scale=1.0, mesh=None, use="TIPS", height=3.0, paint=None, shadows=True):
        kind = self.kinds.setdefault((name, paint), dict(mesh=mesh, use=use, height=height, shadows=shadows, places=[]))
        size = unreal.Vector(*scale) if isinstance(scale, tuple) else unreal.Vector(scale, scale, scale)
        kind["places"].append(unreal.Transform(unreal.Vector(x * M, y * M, z * M), unreal.Rotator(roll=0, pitch=0, yaw=yaw), size))

    def place(self, label):
        actor = spawn(unreal.StreetProps, label=label)
        kinds = []
        for (name, paint), kind in self.kinds.items():
            one = unreal.StreetPropKind()
            for key, value in dict(mesh=kind["mesh"] or prop(name), material=material(paint) if paint else None, use=getattr(unreal.StreetPropUse, kind["use"]),
                                   height=kind["height"], shadows=kind["shadows"], places=kind["places"]).items():
                one.set_editor_property(key, value)
            kinds.append(one)
        actor.set_editor_property("kinds", kinds)
        unreal.log(f"KAIJU {label}: " + ", ".join(f"{n} {len(k['places'])}" for (n, _), k in self.kinds.items()))


street, fixed = Crowd(), Crowd()
# StreetProps takes whatever is lower than 8.9 m away as soon as it comes near a lens. Trees dissolve there leaf by leaf, so none of them may be lower.
HEIGHTS = dict(Lamp=8.5, TrafficLight=7.0, Hydrant=0.9, Bin=1.0, Bench=1.0, Mailbox=1.3, Newsstand=3.0, Subway=3.9, Steam=3.1, BusStop=2.9, Barrier=1.1,
               Scaffold=4.2, Tree_1=12, Tree_2=10, Tree_3=14, Tree_4=9, Tree_5=12, Tree_6=9, Shrub_1=1.5, Shrub_2=1.3, Lawnfence=1.0, Fountain=6.0, Billboard=13)
# How far the leaves of each kind of tree reach from its trunk, and the bed of earth and fallen leaves under it.
CROWNS, BEDS = {1: 4.3, 2: 3.4, 3: 6.0, 4: 2.0}, {1: 4.8, 2: 4.3, 3: 6.7, 4: 2.9}


def stand(name, x, y, yaw=0.0, scale=1.0, z=None):
    # What is built into the ground doesn't go over in one piece.
    rooted = name in ("Fountain", "Subway")
    (fixed if rooted else street).add(name, x, y, 0.18 if z is None else z, yaw, scale, height=HEIGHTS[name], use="FIXED" if rooted else "STEAMS" if name == "Steam" else "TIPS")


def tree(kind, x, y, yaw, scale=1.0, z=None):
    """One of four kinds. Of planes and pears there are two different ones, so that a row of them doesn't look cast. On a sidewalk it gets a pit."""
    odd = int(x * 7 + y * 3) % 2
    stand(f"Tree_{ {1: 5, 4: 6}.get(kind, kind) if odd else kind}", x, y, yaw, scale, z)
    if z is None:
        fixed.add("Treepit", x, y, 0.18, 180 * odd, use="FIXED")


# ---- buildings

LOW = ["Tenement_A", "Tenement_B", "Tenement_C", "Loft_A", "Loft_B", "Loft_C", "Warehouse_A", "Warehouse_B"]
MID = ["Prewar_A", "Prewar_B", "Deco_A", "Deco_B", "Slab_A", "Slab_B"]
HIGH = ["Spire_A", "Glass_A", "Spire_B", "Glass_B"]
SHADES = [(1.0, 1.0, 1.0), (0.82, 0.80, 0.78), (1.08, 1.0, 0.90), (0.92, 0.97, 1.03), (1.05, 0.93, 0.86), (0.72, 0.72, 0.74), (0.95, 0.90, 0.80), (1.12, 1.08, 1.02)]
DATA = {}
last = []


def pick(names):
    """Never the same one as its last few neighbours."""
    fresh = [n for n in names if n not in last[-(len(names) // 2):]] or names
    last.append(dice.choice(fresh))
    return last[-1]


def building(name, x, y, yaw=0.0, stretch=0.12, shade=None):
    if name not in DATA:
        DATA[name] = assets.load_asset(f"/Game/City/Buildings/{name}/DA_{name}")
        if DATA[name] is None:
            raise RuntimeError(f"no building {name}")
    actor = spawn(unreal.DestructibleBuilding, x, y, yaw=yaw, label=f"{name}_{len(actors.get_all_level_actors())}")
    shade = shade or dice.choice(SHADES)
    actor.set_editor_property("data", DATA[name])
    actor.set_editor_property("height_scale", round(1.0 + dice.uniform(-stretch, stretch), 3))
    actor.set_editor_property("tint", unreal.LinearColor(*shade, 1))
    return actor


def low_block(cx, cy, row):
    for side in (-1, 1):
        for i in (-1, 0, 1):
            names = LOW[6:] + LOW[3:4] if row == 5 and side == 1 else LOW[:6]
            building(pick(names), cx + i * 47, cy + side * 22, 0 if side == 1 else 180)


def mid_block(cx, cy, gap):
    for n, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
        if n == gap:
            parking(cx + sx * 34, cy + sy * 21)
        else:
            building(pick(MID), cx + sx * 34, cy + sy * 20.5, 0 if sy == 1 else 180, 0.1)


def high_block(cx, cy):
    for i in (-1, 0, 1):
        building(pick(HIGH), cx + i * 46.5, cy + dice.choice((-6, 0, 6)), dice.choice((0, 180)), 0.08, dice.choice(SHADES[:4]))
    for x in range(-60, 61, 15):
        for side in (-1, 1):
            if dice.random() < 0.6:
                tree(dice.choice((2, 4)), cx + x + dice.uniform(-2, 2), cy + side * 36, dice.uniform(0, 360), dice.uniform(0.6, 0.8))
            elif dice.random() < 0.5:
                stand("Bench", cx + x, cy + side * 34.5, 90 * side)


# ---- streets

CARS = ["Cab"] * 5 + ["Sedan"] * 4 + ["Van"] * 2 + ["Truck"]
WEIGHT = dict(Cab=1600, Sedan=1500, Van=2600, Truck=7000, Bus=12000, Container=9000)
MIDDLE = dict(Container=1.3)
count = dict(cars=0)


def loose(name, x, y, z=0.0, yaw=0.0, tag="Car", paint=None):
    """Something a shockwave can throw."""
    actor = spawn(unreal.StaticMeshActor, x, y, z, yaw=yaw, label=f"{name}_{count['cars']}")
    count["cars"] += 1
    mesh = actor.static_mesh_component
    mesh.set_static_mesh(prop(name))
    if paint:
        slots = [str(s.get_editor_property("material_slot_name")) for s in mesh.static_mesh.get_editor_property("static_materials")]
        mesh.set_material(next(i for i, s in enumerate(slots) if s.startswith("Corrugated")), paint)
    mesh.set_mobility(unreal.ComponentMobility.MOVABLE)
    mesh.set_collision_profile_name("Prop")
    mesh.set_simulate_physics(True)
    mesh.set_mass_override_in_kg("None", WEIGHT[name], True)
    body = mesh.get_editor_property("body_instance")
    body.set_editor_property("start_awake", False)
    mesh.set_editor_property("body_instance", body)
    mesh.set_editor_property("component_tags", [tag])
    mesh.set_editor_property("receives_decals", False)


def parking(cx, cy):
    """A gap in the row: cars, a billboard, a fence."""
    slab(f"Lot_{cx}_{cy}", cx - 30, cy - 17, cx + 30, cy + 17, 0.22, 0.2, "MI_Ground_Asphalt")
    for i in range(9):
        for side in (-1, 1):
            if dice.random() < 0.75:
                loose(dice.choice(CARS[4:]), cx - 24 + i * 6, cy + side * 9, 0.25, 90 * side + dice.uniform(-3, 3))
    stand("Billboard", cx, cy, 90)


def paint(x, y, w, d, yellow=False):
    fixed.add("Paint" + ("Y" if yellow else ""), x, y, 0.0, 0.0, (w, d, 0.05), mesh=CUBE, use="FIXED", paint="MI_Ground_PaintYellow" if yellow else "MI_Ground_Paint", shadows=False)


AVENUES = [-360, -180, 0, 180, 360]
STREETS = [-330, -220, -110, 0, 110, 220, 330]


def lanes(ax, y0, y1):
    for dx in (-0.25, 0.25):
        paint(ax + dx, (y0 + y1) / 2, 0.18, y1 - y0, True)
    for dx in (-7.5, 7.5):
        for i in range(int((y1 - y0) // 9)):
            paint(ax + dx, y0 + 3 + i * 9, 0.2, 3.2)


def crossing(ax, sy):
    for side in (-1, 1):
        # Zebra bars run along the traffic.
        for i in range(-11, 12):
            paint(ax + i * 1.25, sy + side * 12.7, 0.6, 3.4)
        for i in range(-7, 8):
            paint(ax + side * 17.6, sy + i * 1.25, 3.4, 0.6)
        paint(ax + side * 7.3, sy + side * 16.0, 14.0, 0.45)
        paint(ax + side * 21.0, sy - side * 4.9, 0.45, 9.4)


def markings():
    for ax in AVENUES:
        for sy0, sy1 in zip(STREETS, STREETS[1:]):
            lanes(ax, sy0 + 24, sy1 - 24)
        for sy in STREETS:
            crossing(ax, sy)
    for sy in STREETS:
        for a0, a1 in zip(AVENUES, AVENUES[1:]):
            x0, x1 = a0 + 29, a1 - 29
            for dy in (-0.25, 0.25):
                paint((x0 + x1) / 2, sy + dy, x1 - x0, 0.18, True)


def furniture():
    for c, cx in enumerate(COLUMNS):
        for r, cy in enumerate(ROWS):
            kind = PLAN[r][c]
            x0, x1, y0, y1 = cx - 70, cx + 70, cy - 40, cy + 40
            for side, y in ((-1, y0 - 4.2), (1, y1 + 4.2)):
                for i in range(6):
                    x = x0 + 9 + i * 24.5
                    if i % 2 == (side > 0):
                        stand("Lamp", x, y, 90 * side)
                    elif kind != "L" or dice.random() < 0.35:
                        tree(dice.randint(1, 4), x, y + side * -0.8, dice.uniform(0, 360), dice.uniform(0.6, 0.85))
                    if dice.random() < 0.4:
                        stand(dice.choice(("Hydrant", "Bin", "Mailbox", "Bin")), x + dice.uniform(4, 9), y, 90 * side)
            for side, x in ((-1, x0 - 4.2), (1, x1 + 4.2)):
                for i in range(3):
                    stand("Lamp", x, y0 + 14 + i * 26, 180 if side < 0 else 0)
                    if dice.random() < 0.5:
                        stand(dice.choice(("Hydrant", "Bin", "Mailbox")), x, y0 + 20 + i * 20, 0 if side > 0 else 180)
            # Corners
            stand("TrafficLight", x1 + 4.3, y1 + 4.3, 90)
            stand("TrafficLight", x0 - 4.3, y0 - 4.3, -90)
            if dice.random() < 0.45:
                stand("Subway", x1 + 1.6, y0 - 1.9 if dice.random() < 0.5 else y1 + 1.9, 180)
            if dice.random() < 0.5:
                stand("Newsstand", x0 - 2.6, y1 - dice.uniform(4, 20), 180)
            if dice.random() < 0.4:
                stand("BusStop", x1 + 3.4, cy + dice.uniform(-15, 15), 0)
            if kind in "LM" and dice.random() < 0.55:
                start = dice.randrange(3)
                for i in range(3):
                    stand("Scaffold", x0 + 17 + start * 36 + i * 12.1, y1 + 2.4, 90)
    for ax in AVENUES[1:-1]:
        for y in (-190, -75, 40, 185, 262):
            stand("Steam", ax + dice.choice((-4.0, 4.0)), y + dice.uniform(-12, 12), 0, z=0)
    for x in range(-12, 13, 3):
        if dice.random() < 0.7:
            stand("Barrier", x + 180, 318 + dice.uniform(-1, 1), 90 + dice.uniform(-20, 20), z=0)


def clear(x, y, reach=9.0):
    return all(math.hypot(x - sx, y - sy) > reach for sx, sy in STARTS)


STARTS = [(-180, 0), (180, 0)]


def traffic():
    """Everybody left their car where it stood: queues of cabs on the avenues, parked rows in the streets."""
    for ax in AVENUES:
        for lane in (-11.6, -4.0, 4.0, 11.6):
            y = -318 + dice.uniform(0, 14)
            while y < 318:
                near = min(abs(y - sy) for sy in STREETS)
                busy = 0.42 if abs(lane) < 5 else 0.30
                if near > 17 and dice.random() < busy and abs(ax + lane) < 372:
                    name = dice.choice(CARS) if dice.random() > 0.07 else "Bus"
                    if clear(ax + lane, y):
                        loose(name, ax + lane + dice.uniform(-0.4, 0.4), y, 0.05, (90 if lane < 0 else -90) + dice.uniform(-4, 4) + (dice.uniform(-40, 40) if dice.random() < 0.12 else 0))
                    y += 8 if name == "Bus" else 2
                y += dice.uniform(6.5, 11)
    for sy in STREETS:
        for side in (-1, 1):
            for a0, a1 in zip(AVENUES, AVENUES[1:]):
                x = a0 + 27
                while x < a1 - 27:
                    if dice.random() < 0.38 and clear(x, sy + side * 8.4):
                        loose(dice.choice(CARS), x, sy + side * 8.4, 0.05, 0 if side > 0 else 180)
                    x += dice.uniform(6.2, 10)


def park(cx, cy):
    """A lawn behind a low fence. MI_Lawn paints the lawn and the two gravel paths that cross at the fountain, by where the ground lies."""
    ground, own = 0.3, random.Random(58)
    slab("Lawn", cx - 68.6, cy - 38.6, cx + 68.6, cy + 38.6, ground, 0.3, "MI_Lawn")
    slab("Plaza", cx - 12, cy - 12, cx + 12, cy + 12, ground + 0.02, 0.3, "MI_Ground_Cobble")
    stand("Fountain", cx, cy, z=ground + 0.01)

    def kerb(x, y, x1, y1, z=ground, wide=1.0):
        """From one corner to the next, or to the edge of a path."""
        n = round(math.hypot(x1 - x, y1 - y) / 5)
        for i in range(n):
            part = (i + 0.5) / n
            fixed.add("Lawnkerb", cx + x + (x1 - x) * part, cy + y + (y1 - y) * part, z, 90 if y == y1 else 0, (wide, math.hypot(x1 - x, y1 - y) / n / 5, 1), use="FIXED")
    for a in (-1, 1):
        # Level with the gravel where the paths go out to the street.
        kerb(-3.0, a * 38.6, 3.0, a * 38.6, ground - 0.06)
        kerb(a * 68.6, -3.0, a * 68.6, 3.0, ground - 0.06)
        for b in (-1, 1):
            kerb(a * 3.0, b * 38.6, a * 68.75, b * 38.6)
            kerb(a * 68.6, b * 3.0, a * 68.6, b * 38.45)
            kerb(a * 2.6, b * 12, a * 12.15, b * 12)
            kerb(a * 12, b * 2.6, a * 12, b * 11.85)
            # A narrow one, nearly sunk in, along both sides of the paths.
            kerb(a * 12.15, b * 2.6, a * 68.45, b * 2.6, ground - 0.03, 0.5)
            kerb(a * 2.6, b * 12.15, a * 2.6, b * 38.45, ground - 0.03, 0.5)
    thing("Rock", cx - 45, cy + 20, ground, 30)
    thing("Rock", cx + 47, cy - 22, ground, 200)

    def free(x, y):
        return abs(x) > 5 and abs(y) > 5 and math.hypot(x, y) > 17 and math.hypot(x + 45, y - 20) > 10 and math.hypot(x - 47, y + 22) > 10
    trees = []
    for i in range(58):
        x, y = dice.uniform(-65, 65), dice.uniform(-35, 35)
        if free(x, y):
            trees.append([x, y, dice.randint(1, 4), dice.uniform(0, 360), dice.uniform(0.8, 1.25)])
    # Crowns need light. Trees that stand too close push each other away, a little at a time, until each has room of its own.
    for _ in range(200):
        for i, a in enumerate(trees):
            for b in trees[:i]:
                dx, dy = a[0] - b[0], a[1] - b[1]
                short = 0.8 * (CROWNS[a[2]] * a[4] + CROWNS[b[2]] * b[4]) - math.hypot(dx, dy)
                if short > 0:
                    push = short / math.hypot(dx, dy) / 2 + 0.01
                    for one, way in ((a, push), (b, -push)):
                        x, y = one[0] + dx * way, one[1] + dy * way
                        if free(x, y) and abs(x) < 65 and abs(y) < 35:
                            one[:2] = x, y
    for x, y, kind, yaw, scale in trees:
        tree(kind, cx + x, cy + y, yaw, scale, ground - 0.02)
        # At the edge of the lawn a bed is smaller, or it would lie on the sidewalk.
        fixed.add(f"Treebed_{kind}", cx + x, cy + y, ground, own.uniform(0, 360), min(scale, (68.4 - abs(x)) / BEDS[kind], (38.4 - abs(y)) / BEDS[kind]), use="FIXED")
    unreal.log(f"KAIJU {len(trees)} trees in the park, trunks at least {min(math.dist(a[:2], b[:2]) for i, a in enumerate(trees) for b in trees[:i]):.1f} m apart")

    # Uncut grass along the fence, where no mower gets to, and here and there along the paths.
    def grass(x, y, yaw, scale):
        fixed.add(f"Tufts_{own.randint(1, 2)}", cx + x, cy + y, ground, yaw + 180 * own.randint(0, 1), scale, use="FIXED")
    for i in range(28):
        for side in (-1, 1):
            if abs(i * 5 - 67.5) > 4:
                stand("Lawnfence", cx - 67.5 + i * 5, cy + side * 38.6, 90, z=ground + 0.05)
                grass(-67.5 + i * 5, side * 38.3, 90, 1.0)
    for i in range(15):
        for side in (-1, 1):
            if abs(i * 5 - 35) > 4:
                stand("Lawnfence", cx + side * 68.6, cy - 35 + i * 5, 0, z=ground + 0.05)
                grass(side * 68.3, -35 + i * 5, 0, 1.0)
    for i in range(44):
        along, side = own.uniform(15, 64), own.choice((-1, 1))
        if i % 3:
            grass(own.choice((-1, 1)) * along, side * own.uniform(2.75, 3.0), 90 + own.uniform(-4, 4), (1.0, own.uniform(0.3, 0.8), 0.55))
        else:
            grass(side * own.uniform(2.75, 3.0), own.choice((-1, 1)) * (12 + (along - 15) * 0.5), own.uniform(-4, 4), (1.0, own.uniform(0.3, 0.8), 0.55))
    # Shrubs stand together, a step inside the fence.
    for i in range(17):
        x, y = own.choice((-1, 1)) * own.uniform(8, 64), own.choice((-1, 1)) * own.uniform(35.4, 36.8)
        if i % 3 == 0:
            x, y = own.choice((-1, 1)) * own.uniform(65.2, 66.8), own.choice((-1, 1)) * own.uniform(6, 33)
        kind = 1 + (own.random() < 0.3)
        for _ in range(own.randint(2, 5)):
            sx, sy = x + own.uniform(-3.2, 3.2) * (i % 3 > 0) + own.uniform(-0.7, 0.7), y + own.uniform(-3.2, 3.2) * (i % 3 == 0) + own.uniform(-0.7, 0.7)
            if abs(sx) < 67.2 and abs(sy) < 37.3 and all(math.dist((sx, sy), one[:2]) > 1.6 for one in trees):
                stand(f"Shrub_{kind}", cx + sx, cy + sy, own.uniform(0, 360), own.uniform(0.75, 1.2), ground - 0.02)
    # Two benches on each side of the fountain, with the way to it between them.
    for quarter in range(4):
        a = math.radians(quarter * 90)
        for side in (-1, 1):
            stand("Bench", cx + 10.8 * math.cos(a) - side * 5.4 * math.sin(a), cy + 10.8 * math.sin(a) + side * 5.4 * math.cos(a), quarter * 90 + 180, z=ground + 0.02)


def docks():
    slab("Dockside", WEST, 345, EAST, SHORE - 1.75, 0.12, 0.3, "MI_Ground_Dock")
    for i, x in enumerate(range(WEST + 10, EAST, 20)):
        thing("Quay", x, SHORE - 1.75, 0, label=f"Quay_S{i}")
    for i, y in enumerate(range(NORTH + 10, SHORE, 20)):
        thing("Quay", EAST - 1.75, y, 0, -90, label=f"Quay_E{i}")
        thing("Quay", WEST + 1.75, y, 0, 90, label=f"Quay_W{i}")
    building("Crane", -210, 415, 90, 0.0, (1, 1, 1))
    building("Crane", -95, 415, 90, 0.0, (1, 1, 1))
    building("Shed", 95, 395, 0, 0.0, (1, 1, 1))
    building("Shed", 160, 395, 0, 0.0, (1, 1, 1))
    building("Shed", 290, 395, 0, 0.0, (1, 1, 1))
    ship = spawn(unreal.MooredShip, -150, SHORE + 22, WATER, label="Ship")
    ship.set_editor_property("mesh", prop("Ship"))
    # The house at the stern, the containers, and a bow in two steps
    ship.set_editor_property("walls", [unreal.Box(unreal.Vector(x0, -half, -6), unreal.Vector(x1, half, top))
                                       for x0, x1, half, top in ((-89, -50, 14.6, 36), (-50, 62, 15.0, 25), (62, 76, 11.0, 17), (76, 89, 5.0, 13))])
    colors = [linear(c) for c in ("8C3B2A", "2F5B7C", "B88A2E", "5F6B5A", "9A9A96", "7A2E3A", "2F6F62")]
    paints = []
    for i, color in enumerate(colors):
        path = f"/Game/City/Materials/MI_Container_{i}"
        one = assets.load_asset(path) if assets.does_asset_exist(path) else tools.create_asset(f"MI_Container_{i}", "/Game/City/Materials", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        lib.set_material_instance_parent(one, material("MI_Corrugated"))
        lib.set_material_instance_vector_parameter_value(one, "Tint", color)
        paints.append(save(one))
    for bx, by in ((-330, 372), (-290, 372), (-250, 372), (-160, 372), (-120, 372), (-60, 372), (-20, 385), (-330, 402), (-290, 402), (-20, 412), (230, 380), (345, 390), (20, 365), (20, 408), (225, 412), (345, 420), (-160, 402), (-60, 402)):
        for lane in range(3):
            for level in range(dice.randint(1, 3)):
                loose("Container", bx + dice.uniform(-0.2, 0.2), by + (lane - 1) * 2.9, 0.15 + level * 2.62, dice.uniform(-1, 1), "Box", dice.choice(paints))
    for i in range(12):
        stand("Lamp", WEST + 30 + i * 64, 352, 90)
    for i in range(26):
        loose(dice.choice(("Truck", "Truck", "Van", "Sedan")), dice.uniform(WEST + 20, EAST - 20), dice.choice((357, 361, 428)), 0.15, dice.choice((0, 180)) + dice.uniform(-6, 6))
    for x in (40, 230):
        thing("Pier", x, SHORE - 1, label=f"Pier_{x}")
        slab(f"Pier_{x}_deck", x - 5.3, SHORE - 1, x + 5.3, SHORE + 59.5, 0.0, 8, None, True, hidden=True)
    backdrop(prop("Tug"), 78, SHORE + 86, 60, z=WATER, label="Tug")


def linear(hexed):
    parts = [int(hexed[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return unreal.LinearColor(*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts], 1)


def ground():
    slab("Street", WEST, FAR_NORTH, EAST, SHORE, 0, 10, "MI_Ground_Asphalt", True)
    for c, cx in enumerate(COLUMNS):
        for r, cy in enumerate(ROWS):
            slab(f"Walk_{c}{r}", cx - 70 - WALK, cy - 40 - WALK, cx + 70 + WALK, cy + 40 + WALK, 0.18, 0.3, "MI_Ground_Sidewalk")
    slab("Promenade_E", 380, FAR_NORTH, EAST, 345, 0.18, 0.3, "MI_Ground_Sidewalk")
    slab("Promenade_W", WEST, FAR_NORTH, -380, 345, 0.18, 0.3, "MI_Ground_Sidewalk")
    # Giants can wade out a little way. The bed is low enough to be wet and high enough to climb out of again.
    slab("Bed_South", WEST - 400, SHORE, EAST + 400, SHORE + 400, -4.0, 10, "MI_Ground_Dirt", True)
    slab("Bed_East", EAST, FAR_NORTH, EAST + 400, SHORE, -4.0, 10, "MI_Ground_Dirt", True)
    slab("Bed_West", WEST - 400, FAR_NORTH, WEST, SHORE, -4.0, 10, "MI_Ground_Dirt", True)
    water = spawn(unreal.StaticMeshActor, 0, 0, WATER, label="Water")
    mesh = water.static_mesh_component
    mesh.set_static_mesh(PLANE)
    mesh.set_material(0, material("MI_Water"))
    mesh.set_collision_profile_name("NoCollision")
    mesh.set_editor_property("cast_shadow", False)
    water.set_actor_scale3d(unreal.Vector(12000, 12000, 1))
    # The end of the arena: house fronts and wreckage on land, open water at sea.
    for label, box in dict(West=(WEST - 80, NORTH - 20, WEST - 60, SHORE + 90), North=(WEST - 80, NORTH - 20, EAST + 80, NORTH), South=(WEST - 80, SHORE + 70, EAST + 80, SHORE + 90),
                           East=(EAST + 60, NORTH - 20, EAST + 80, SHORE + 90)).items():
        slab(f"Edge_{label}", *box, 300, 320, None, True, hidden=True, profile="Building")


def backdrop(mesh, x, y, yaw=0.0, stretch=1.0, shade=(1, 1, 1), label=None, z=0.0):
    """Something nobody reaches, but behind which the camera can end up."""
    actor = spawn(unreal.BackdropPiece, x, y, z, yaw=yaw, label=label or f"Beyond_{x:.0f}_{y:.0f}")
    actor.set_editor_property("mesh", mesh)
    actor.set_editor_property("tint", unreal.LinearColor(*shade, 1))
    actor.set_actor_scale3d(unreal.Vector(1, 1, stretch))
    return actor


def beyond():
    """Water on three sides. To the north the city goes on, but wreckage closes the avenues."""
    def house(name):
        return (DATA.get(name) or assets.load_asset(f"/Game/City/Buildings/{name}/DA_{name}")).get_editor_property("intact")
    for depth, base in enumerate((24, 67, 136, 184)):
        for cx in COLUMNS:
            for i in (-1, 1):
                name = dice.choice(MID if depth < 2 else HIGH + MID)
                backdrop(house(name), cx + i * 33, NORTH - base, dice.choice((0, 180)), dice.uniform(0.85, 1.2), dice.choice(SHADES))
    for cx in COLUMNS:
        for i, (y0, y1) in enumerate(((NORTH - 90, NORTH - 5), (NORTH - 210, NORTH - 112))):
            slab(f"Walk_N{i}_{cx}", cx - 75, y0, cx + 75, y1, 0.18, 0.3, "MI_Ground_Sidewalk")
    for i, ax in enumerate(AVENUES):
        backdrop(prop(f"StreetEnd_{i % 3 + 1}"), ax + (-3 if i == 0 else 3 if i == 4 else 0), NORTH - 15, 90, label=f"StreetEnd_{ax}")
    # Over the wreckage one looks up the avenues as far as the skyline: more blocks, and cars nobody came back for.
    streets = [NORTH - 101 - i * 120 for i in range(5)]
    for sy in streets[1:]:
        for cx in COLUMNS:
            slab(f"Walk_N{sy}_{cx}", cx - 75, sy - 109, cx + 75, sy - 11, 0.18, 0.3, "MI_Ground_Sidewalk")
            for side in (-1, 1):
                for back in (35, 83):
                    name = dice.choice(MID + HIGH[:2])
                    fixed.add(name, cx + side * 33, sy - back, 0, dice.choice((0, 180)), (1, 1, dice.uniform(0.8, 1.2)), mesh=house(name), use="FIXED")
    for ax in AVENUES:
        lanes(ax, streets[0] + 24, NORTH - 38)
        for sy in streets:
            crossing(ax, sy)
            lanes(ax, sy - 96, sy - 24)
            for side in (-1, 1):
                for i in range(4):
                    fixed.add("Lamp", ax + side * 15.8, sy - 25 - i * 24, 0.18, 180 if side > 0 else 0, use="FIXED")
            for lane in (-11.6, -4.0, 4.0, 11.6):
                for i in range(7):
                    if dice.random() < 0.3 and abs(ax + lane) < 372:
                        fixed.add(dice.choice(CARS), ax + lane + dice.uniform(-0.4, 0.4), sy - 24 - i * 11.5, 0.05, (90 if lane < 0 else -90) + dice.uniform(-6, 6), use="FIXED")
    for y in range(NORTH - 10, FAR_NORTH, -20):
        fixed.add("Quay", EAST - 1.75, y, 0, -90, use="FIXED")
        fixed.add("Quay", WEST + 1.75, y, 0, 90, use="FIXED")
    for y in range(NORTH - 75, FAR_NORTH, -125):
        backdrop(prop("PierShed"), WEST - 64, y, 180, label=f"PierShed_{y}")

    strips = ["Skyline_1", "Skyline_2", "Skyline_3"]
    for x, name in ((-100, strips[0]), (500, strips[1])):
        fixed.add(name, x, FAR_NORTH - 20, 0, 0, (1, 1, 1.0), use="FIXED")
    for i in range(-3, 4):
        fixed.add(strips[(i + 1) % 3], -1650 - 50 * (i % 2), i * 600 + 100, WATER, -90, (1, 1, 0.45), use="FIXED")
        fixed.add(strips[(i + 2) % 3], 1750 + 50 * (i % 2), i * 600 - 200, WATER, 90, (1, 1, 0.42), use="FIXED")
        fixed.add(strips[i % 3], i * 600 + 300, 2600 + 80 * (i % 2), WATER, 180, (1, 1, 0.5), use="FIXED")
    for label, box in dict(E=(1750, -2600, 2350, 2600), S=(-3200, 2600, 3200, 3200), W=(-2250, -2600, -1650, 2600)).items():
        slab(f"Far_shore_{label}", *box, 1.5, 6, "MI_Ground_Concrete")
    thing("Bridge", 480 + 550, -110, WATER, 0)
    # Its near end lies in a stone anchorage on the shore.
    backdrop(prop("Anchorage"), 491, -110, label="Anchorage")
    thing("Ship", 1000, 1300, WATER, 12, label="Ship_far")
    thing("Tug", 330, SHORE + 170, WATER, -20, label="Tug_far")
    thing("Ferry", -760, 150, WATER, 78)
    thing("Ship", -1150, 820, WATER, -35, label="Ship_west")
    thing("Tug", -540, -30, WATER, 115, label="Tug_west")
    # All that is left of older piers
    for i, (x, y, name) in enumerate(((-502, -235, "Pilings"), (-496, -20, "Pilings_2"), (-505, 215, "Pilings"), (-490, 330, "Pilings_2"))):
        thing(name, x, y, WATER, 90 + (i % 2) * 180, label=f"Pilings_{i}")


def sky():
    # Low from the west-south-west, straight down the cross streets.
    sun = spawn(unreal.DirectionalLight, z=300, pitch=-13, yaw=-14, label="Sun")
    light = sun.light_component
    light.set_mobility(unreal.ComponentMobility.MOVABLE)
    for key, value in dict(intensity=8.0, use_temperature=True, temperature=4700.0, dynamic_shadow_distance_movable_light=1500 * M, atmosphere_sun_light=True,
                           light_source_angle=0.9, volumetric_scattering_intensity=1.6, cast_cloud_shadows=False, cast_shadows_on_clouds=False).items():
        light.set_editor_property(key, value)
    spawn(unreal.SkyAtmosphere, label="Air")
    dome = spawn(unreal.SkyLight, z=300, label="Sky").light_component
    dome.set_mobility(unreal.ComponentMobility.MOVABLE)
    dome.set_editor_property("real_time_capture", True)
    dome.set_editor_property("intensity", 2.6)
    clouds = spawn(unreal.VolumetricCloud, label="Clouds")
    clouds.get_component_by_class(unreal.VolumetricCloudComponent).set_editor_property("material", cloud_cover())
    fog = spawn(unreal.ExponentialHeightFog, z=0, label="Haze").component
    for key, value in dict(fog_density=0.012, fog_height_falloff=0.09, enable_volumetric_fog=True, volumetric_fog_scattering_distribution=0.55, volumetric_fog_extinction_scale=1.0,
                           volumetric_fog_distance=60000.0, start_distance=2000.0).items():
        fog.set_editor_property(key, value)
    look = spawn(unreal.PostProcessVolume, label="Look")
    look.set_editor_property("unbound", True)
    s = look.get_editor_property("settings")
    for key, value in dict(auto_exposure_min_brightness=-1.0, auto_exposure_max_brightness=3.0, auto_exposure_bias=0.1, bloom_intensity=0.55, vignette_intensity=0.38,
                           motion_blur_amount=0.16, local_exposure_shadow_contrast_scale=0.72, local_exposure_highlight_contrast_scale=0.85, color_contrast=unreal.Vector4(1.02, 1.02, 1.02, 1.0), color_saturation=unreal.Vector4(0.92, 0.92, 0.92, 1.0),
                           color_gain_highlights=unreal.Vector4(1.04, 1.0, 0.94, 1.0), color_gain_shadows=unreal.Vector4(0.95, 1.0, 1.05, 1.0),
                           film_slope=0.88, film_toe=0.5).items():
        s.set_editor_property("override_" + key, True)
        s.set_editor_property(key, value)
    look.set_editor_property("settings", s)


def cloud_cover():
    path = "/Game/City/Materials/MI_Clouds"
    one = assets.load_asset(path) if assets.does_asset_exist(path) else tools.create_asset("MI_Clouds", "/Game/City/Materials", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    parent = unreal.load_asset("/Engine/EngineSky/VolumetricClouds/m_SimpleVolumetricCloud_Inst")
    lib.set_material_instance_parent(one, parent)
    for name in lib.get_scalar_parameter_names(parent):
        unreal.log(f"KAIJU cloud {name} {lib.get_material_instance_scalar_parameter_value(parent, name)}")
    for name, value in dict(Cloud_GlobalCoverage=-0.02, StormClouds=0.1).items():
        lib.set_material_instance_scalar_parameter_value(one, name, value)
    return save(one)


world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
world.get_world_settings().set_editor_property("kill_z", -200 * M)
sky()
ground()
gaps = iter((2, None, 0, None, 3, None, 1, None, 0, None))
for r, cy in enumerate(ROWS):
    for c, cx in enumerate(COLUMNS):
        {"L": lambda: low_block(cx, cy, r), "M": lambda: mid_block(cx, cy, next(gaps)), "T": lambda: high_block(cx, cy), "P": lambda: park(cx, cy)}[PLAN[r][c]]()
markings()
furniture()
traffic()
docks()
beyond()
street.place("Street_things")
fixed.place("Painted_and_far")
for tag, (x, y), yaw in (("Golem", STARTS[0], 0), ("Fenrir", STARTS[1], 180)):
    begin = spawn(unreal.PlayerStart, x, y, 0, yaw=yaw, label=f"Start_{tag}")
    begin.set_editor_property("player_start_tag", tag)
unreal.log(f"KAIJU {count['cars']} loose things")
if not unreal.EditorLoadingAndSavingUtils.save_map(world, "/Game/Maps/L_NewYork"):
    raise RuntimeError("could not save the map")
unreal.log("KAIJU map ready")
