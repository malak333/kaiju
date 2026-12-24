"""Creates the monster data and the two gray-box levels. Existing assets are left alone.

KAIJU_REBUILD_MAPS=L_Gym,L_NewYork   builds those levels again, losing changes made in the editor
KAIJU_RESET_DATA=Golem,Fenrir        puts those monsters back to the build plan's starting numbers
"""
import os
import unreal

M = 100.0  # centimetres in a metre
assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
CUBE = unreal.load_asset("/Engine/BasicShapes/Cube")
GRID = unreal.load_asset("/Engine/EngineMaterials/WorldGridMaterial")
BUILDING = unreal.load_asset("/Game/Materials/M_Building")  # from make_materials.py, which has to run first
if BUILDING is None:
    raise RuntimeError("run make_materials.py first")


def asked(name):
    return [part for part in os.environ.get(name, "").split(",") if part]


def monster(name, kind):
    path = f"/Game/Monsters/DA_{name}"
    if assets.does_asset_exist(path):
        if name not in asked("KAIJU_RESET_DATA"):
            unreal.log(f"KAIJU kept {path}")
            return
        data = assets.load_asset(path)
    else:
        factory = unreal.DataAssetFactory()
        factory.set_editor_property("data_asset_class", unreal.MonsterData)
        data = unreal.AssetToolsHelpers.get_asset_tools().create_asset(f"DA_{name}", "/Game/Monsters", unreal.MonsterData, factory)
    if data is None:
        raise RuntimeError(f"could not create {path}")
    data.fill_starting_numbers(kind)
    if not assets.save_loaded_asset(data, False):
        raise RuntimeError(f"could not save {path}")
    unreal.log(f"KAIJU wrote {path}")


def spawn(cls, x=0, y=0, z=0, pitch=0, yaw=0):
    actor = actors.spawn_actor_from_class(cls, unreal.Vector(x * M, y * M, z * M), unreal.Rotator(roll=0, pitch=pitch, yaw=yaw))
    if actor is None:
        raise RuntimeError(f"could not spawn {cls}")
    return actor


def box(label, x, y, size, profile, bottom=0.0, yaw=0):
    """A gray box standing on the ground. Metres."""
    actor = spawn(unreal.StaticMeshActor, x, y, bottom + size[2] / 2, yaw=yaw)
    mesh = actor.static_mesh_component
    mesh.set_static_mesh(CUBE)
    mesh.set_material(0, BUILDING if profile == "Building" else GRID)
    mesh.set_collision_profile_name(profile)
    actor.set_actor_scale3d(unreal.Vector(*size))
    actor.set_actor_label(label)
    return actor


def loose(actor, mass):
    """Something a shockwave can throw. Kilograms."""
    mesh = actor.static_mesh_component
    mesh.set_mobility(unreal.ComponentMobility.MOVABLE)
    mesh.set_simulate_physics(True)
    mesh.set_mass_override_in_kg("None", mass, True)


def start(name, x, y, yaw):
    actor = spawn(unreal.PlayerStart, x, y, 0, yaw=yaw)
    actor.set_editor_property("player_start_tag", name)
    actor.set_actor_label(f"Start_{name}")


def walls(width, depth):
    """Nobody runs or is thrown off the map. The camera sees through them like any building."""
    for side in (-1, 1):
        box(f"Wall_X{side}", side * (width / 2 + 5), 0, (10, depth + 20, 45), "Building")
        box(f"Wall_Y{side}", 0, side * (depth / 2 + 5), (width, 10, 45), "Building")


def daylight():
    sun = spawn(unreal.DirectionalLight, z=300, pitch=-32, yaw=-125)
    light = sun.light_component
    light.set_mobility(unreal.ComponentMobility.MOVABLE)
    light.set_editor_property("dynamic_shadow_distance_movable_light", 1200 * M)
    light.set_editor_property("atmosphere_sun_light", True)
    spawn(unreal.SkyAtmosphere)
    sky = spawn(unreal.SkyLight, z=300).light_component
    sky.set_mobility(unreal.ComponentMobility.MOVABLE)
    sky.set_editor_property("real_time_capture", True)
    spawn(unreal.ExponentialHeightFog)


def level(name, build):
    path = f"/Game/Maps/{name}"
    if assets.does_asset_exist(path) and name not in asked("KAIJU_REBUILD_MAPS"):
        unreal.log(f"KAIJU kept {path}")
        return
    world = unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    if world is None:
        raise RuntimeError(f"could not start {name}")
    world.get_world_settings().set_editor_property("kill_z", -200 * M)
    daylight()
    build()
    if not unreal.EditorLoadingAndSavingUtils.save_map(world, path):
        raise RuntimeError(f"could not save {path}")
    unreal.log(f"KAIJU wrote {path}")


def gym():
    """One square kilometre to run in, with a street of buildings and small things for scale."""
    box("Floor", 0, 0, (1300, 1300, 10), "BlockAll", bottom=-10)
    walls(1000, 1000)
    start("Golem", 0, 0, 0)
    start("Fenrir", 0, 70, 0)
    for i in range(4):
        box(f"House_{i}", 90 + i * 45, -55, (36, 30, 24 + 5 * i), "Building")
        box(f"Block_{i}", 90 + i * 45, 125, (36, 30, 60 + 15 * i), "Building")
    box("Tower", 330, 0, (45, 45, 200), "Building")
    box("Rubble", -150, 0, (50, 40, 3), "Rubble")
    for i in range(10):
        side = -1 if i % 2 else 1
        loose(box(f"Car_{i}", 14 + i * 11, side * (17 + i % 3), (4.5, 1.8, 1.5), "Prop", yaw=8 * (i % 4)), 1500)
        box(f"Lamp_{i}", 10 + i * 25, side * 24, (0.3, 0.3, 9), "Prop")
    loose(box("Bus_0", 26, -21, (12, 2.5, 3.2), "Prop"), 12000)
    loose(box("Bus_1", 60, 22, (12, 2.5, 3.2), "Prop", yaw=12), 12000)


def new_york():
    """Only the ground for now: the plan builds the waterfront in Step 8."""
    box("Ground", 0, 0, (1000, 940, 10), "BlockAll", bottom=-10)
    walls(720, 660)
    start("Golem", -100, 0, 0)
    start("Fenrir", 100, 0, 180)


monster("Golem", unreal.MonsterKind.GOLEM)
monster("Fenrir", unreal.MonsterKind.FENRIR)
level("L_Gym", gym)
level("L_NewYork", new_york)
unreal.log("KAIJU content ready")
