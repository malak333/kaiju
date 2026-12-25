"""Brings the city from Art/Generated/City into Unreal: textures, materials, buildings with their debris, props, sounds and data.

Run the make_city_*.py scripts in Scripts/art first. KAIJU_CITY=Materials,Buildings,Props,Docks,Sounds,Data does only those parts;
KAIJU_CITY_ONLY=Tenement_A,SM_Cab only those models. KAIJU_KEEP_MODELS=1 leaves the
models of the buildings and their debris as they are. Files that are missing are skipped and said so.
"""
import glob
import json
import os
import re
import sys
import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kaiju_tools
from kaiju_tools import *

kaiju_tools.SOURCE = CITY = GENERATED + "/City"
PARTS = [p for p in os.environ.get("KAIJU_CITY", "Materials,Buildings,Props,Docks,Sounds,Data").split(",") if p]
KEEP = bool(os.environ.get("KAIJU_KEEP_MODELS"))
ONLY = [p for p in os.environ.get("KAIJU_CITY_ONLY", "").split(",") if p]

# Metres that one repeat of each texture set covers.
TILES = dict(BrickRed=4, BrickBrown=4, BrickPale=4, Limestone=6, Concrete=6, Panel=6, Terracotta=4, PaintedMetal=3, Steel=4, Rust=3,
             Corrugated=2.4, RoofTar=6, Asphalt=8, Sidewalk=6, Cobble=4, Dirt=6, Grass=4, Wood=3, Bark=2, Leaves=2, Rubble=8, Inside=6)
# Each building colours its own walls a little; roofs, glass and torn floors stay as they are.
WALLS = {"BrickRed", "BrickBrown", "BrickPale", "Limestone", "Concrete", "Panel", "Terracotta"}
GRIME = dict(Steel=0.5, PaintedMetal=0.6, Leaves=0.25, Grass=0.5, Corrugated=0.8, Rubble=0.5, Inside=0.4)
# Metres from the lens within which these dissolve. Nobody wants to look through a tree.
LENS = dict(Leaves=26.0, Bark=20.0)
FLAT = unreal.TextureGroup.TEXTUREGROUP_WORLD


def fade_mask(g, lens=False):
    """Custom primitive data 0 and 5: how far the camera of the left (or only) and of the right half of the screen sees through it, see FSeenThrough.
    Only the _Fade twins use this, and leaves, which give way to the lens."""
    left, right = (g.node("ScalarParameter", parameter_name=name, use_custom_primitive_data=True, primitive_data_index=i) for name, i in (("Fade", 0), ("FadeRight", 5)))
    seen = g.code("return 1.0 - (ResolvedView.ViewRectMin.x > 0.5 ? Right : Left);", 1, Left=left, Right=right)
    if lens:
        seen = g.code("float Away = distance(LWCToFloat(World), LWCToFloat(ResolvedView.WorldCameraOrigin)) * 0.01; return min(Seen, Room > 0.0 ? smoothstep(Room * 0.5, Room, Away) : 1.0);",
                      1, World=g.node("WorldPosition"), Seen=seen, Room=number(g, "LensRoom", 0.0))
    dither = g.node("MaterialFunctionCall")
    dither.set_material_function(unreal.load_asset("/Engine/Functions/Engine_MaterialFunctions02/Utility/DitherTemporalAA"))
    g.join(seen, "", dither, lib.get_material_expression_input_names(dither)[0])
    # Gone means gone, without grain. Only the foot of the walls stays, to show where a building stands, and not right in front of the lens.
    dither = g.code("float3 At = LWCToFloat(World); float Away = distance(At.xy, LWCToFloat(ResolvedView.WorldCameraOrigin).xy) * 0.01;\n"
                    "return At.z * 0.01 < Foot * smoothstep(25.0, 60.0, Away) ? 1.0 : Seen < 0.02 ? 0.0 : Dither;",
                    1, World=g.node("WorldPosition"), Seen=seen, Dither=dither, Foot=number(g, "Foot", 1.6))
    shadow = g.node("ShadowReplace")
    solid = g.node("Constant", r=1.0)
    g.join(dither, "", shadow, "Default")
    g.join(solid, "", shadow, "Shadow")
    g.finish(shadow, "", P.MP_OPACITY_MASK)


USED = dict(used_with_nanite=True, used_with_geometry_collections=True, used_with_instanced_static_meshes=True)


def number(g, name, value, **more):
    return g.node("ScalarParameter", parameter_name=name, default_value=value, **more)


def picture(g, name, image, kind):
    made = g.node("TextureSampleParameter2D", parameter_name=name, texture=image)
    made.set_editor_property("sampler_type", {"Color": unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, "Normal": unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL,
                                              "ORM": unreal.MaterialSamplerType.SAMPLERTYPE_MASKS}[kind])
    made.set_editor_property("sampler_source", unreal.SamplerSourceMode.SSM_WRAP_WORLD_GROUP_SETTINGS)
    return made


def city_material(grime_image, first):
    """Every wall, roof, street and prop. UVs are metres; Flat takes them from the world instead, for the ground."""
    g = Graph("/Game/City/Materials/M_City", **USED)
    uv = g.node("TextureCoordinate")
    world = g.node("WorldPosition")
    ground = g.node("StaticSwitchParameter", parameter_name="Flat", default_value=False)
    flat = g.code("return World.xy * 0.01;", 2, World=world)
    g.join(flat, "", ground, "True")
    g.join(uv, "", ground, "False")
    place = g.code("return UV / Tile;", 2, UV=ground, Tile=number(g, "Tile", 4.0))
    color, normal, orm = (picture(g, name, first[name], name) for name in ("Color", "Normal", "ORM"))
    for one in (color, normal, orm):
        g.join(place, "", one, "UVs")
    grime = picture(g, "GrimeMap", grime_image, "ORM")
    wide = g.code("return UV / 47.0;", 2, UV=ground)
    g.join(wide, "", grime, "UVs")

    tint = g.node("VectorParameter", parameter_name="Tint", default_value=unreal.LinearColor(1, 1, 1, 1))
    own = g.code("return float3(R, G, B);", 3, **{c: number(g, "Own" + c, 1.0, use_custom_primitive_data=True, primitive_data_index=2 + i) for i, c in enumerate("RGB")})
    up = g.node("VertexNormalWS")
    share = number(g, "TintByBuilding", 0.0)
    dirt = number(g, "Grime", 1.0)
    shown = g.code(
        "// Whatever no building tints, like bricks on a heap or the stone of a quay, has zeros there. That means its own colour, not black.\n"
        "float3 C = Albedo * Tint.rgb * lerp(1.0, any(Own) ? Own : 1.0, Share);\n"
        "// Big soft patches, water streaks down the walls, and dust settled on whatever faces up.\n"
        "float Top = saturate(Up.z * 1.6 - 0.6);\n"
        "float Patch = lerp(1.18, 0.68, Dirt.x);\n"
        "float Streak = lerp(1.0, 0.62, smoothstep(0.45, 0.95, Dirt.y) * (1.0 - Top));\n"
        "C *= lerp(1.0, Patch * Streak, Amount);\n"
        "return lerp(C, C * 0.6 + float3(0.11, 0.10, 0.085), Top * 0.35 * Amount * (1.0 - Ground));",
        3, Albedo=(color, "RGB"), Tint=(tint, ""), Own=own, Share=share, Up=up, Dirt=(grime, "RGB"), Amount=dirt, Ground=number(g, "IsGround", 0.0))
    g.finish(shown, "", P.MP_BASE_COLOR)
    bumpy = g.code("return normalize(float3(N.xy * Strength, N.z));", 3, N=(normal, "RGB"), Strength=number(g, "Bumps", 1.0))
    g.finish(bumpy, "", P.MP_NORMAL)
    wet = g.code("float Puddle = Ground * smoothstep(0.52, 0.72, 1.0 - Dirt.x) * Wet; return saturate(lerp(M.y * (1.0 + 0.15 * (Dirt.z - 0.5)), 0.12, Puddle));",
                 1, M=(orm, "RGB"), Dirt=(grime, "RGB"), Ground=number(g, "IsGround", 0.0), Wet=number(g, "Wet", 0.6))
    g.finish(wet, "", P.MP_ROUGHNESS)
    g.finish(orm, "R", P.MP_AMBIENT_OCCLUSION)
    g.finish(orm, "B", P.MP_METALLIC)
    fade_mask(g, True)
    return g.save()


ROOM = """
// UV counts windows; behind each one is a small room, found by following the look through the glass. U runs right, V runs up.
float2 Where = float2(UV.x, 1.0 - UV.y);
float2 Id = floor(Where) + floor(Own.xy * 977.0);
float2 F = frac(Where);
float4 H = frac(sin(float4(dot(Id, float2(127.1, 311.7)), dot(Id, float2(269.5, 183.3)), dot(Id, float2(419.2, 371.9)), dot(Id, float2(97.3, 157.1)))) * 43758.5453);
float3 D = normalize(float3(-Look.x, Look.y, -max(Look.z, 0.05)));
D.z = abs(D.z);
float3 Lo = float3(-0.55, -0.12, 0.0), Hi = float3(1.55, 1.12, 1.9);
float3 T = float3((D.x > 0 ? Hi.x - F.x : Lo.x - F.x) / (abs(D.x) < 1e-4 ? 1e-4 : D.x), (D.y > 0 ? Hi.y - F.y : Lo.y - F.y) / (abs(D.y) < 1e-4 ? 1e-4 : D.y), Hi.z / D.z);
float Hit = min(T.x, min(T.y, T.z));
float3 At = float3(F, 0) + D * Hit;
float3 Paint = lerp(float3(0.42, 0.37, 0.30), float3(0.30, 0.36, 0.40), H.z) * (0.55 + 0.6 * H.w);
float Bright = Hit == T.y ? (D.y > 0 ? 0.95 : 0.28) : Hit == T.z ? 0.75 : 0.55;
// Furniture: a dark shape along the back wall.
Bright *= Hit == T.z && At.y < 0.32 + 0.2 * frac(H.x * 7.0) && frac(At.x * 1.3 + H.y * 5.0) > 0.35 ? 0.35 : 1.0;
Bright *= 1.0 / (1.0 + 0.35 * At.z);
float Lit = step(1.0 - LitShare, H.x);
float Hole = 0.0;
if (Broken > H.y * 0.98 + 0.01) {
    float2 C = F - float2(0.35 + 0.3 * H.z, 0.35 + 0.3 * H.w);
    float A = atan2(C.y, C.x) * 2.546;
    float N = lerp(frac(sin(floor(A) * 12.9 + H.x * 91.0) * 437.5), frac(sin((floor(A) + 1.0) * 12.9 + H.x * 91.0) * 437.5), abs(frac(A) * 2.0 - 1.0));
    Hole = step(length(C * float2(1.0, 0.8)), 0.24 + 0.42 * N);
    Lit *= step(0.72, H.w);
}
float Blind = H.w < 0.55 ? 1.0 - H.w * 1.1 : 1.0;
float Covered = step(Blind, F.y) * (1.0 - Hole) * (1.0 - 0.35 * step(0.7, frac(F.y * 22.0)));
float3 Lamp = H.y > 0.6 ? float3(0.95, 0.90, 0.80) : H.y > 0.25 ? float3(1.0, 0.70, 0.38) : float3(1.0, 0.55, 0.24);
float3 Room = Paint * Bright * (Lit > 0 ? Lamp * Glow * (0.6 + 0.8 * H.z) : float3(0.012, 0.014, 0.017) * Glow * 0.25);
Room = lerp(Room, Lit > 0 ? Lamp * 0.22 * Glow : 0.0, Covered);
"""


def glass_material():
    g = Graph("/Game/City/Materials/M_Glass", **USED)
    uv = g.node("TextureCoordinate")
    look = g.node("Transform")
    look.set_editor_property("transform_source_type", unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD)
    look.set_editor_property("transform_type", unreal.MaterialVectorCoordTransform.TRANSFORM_TANGENT)
    g.join(g.node("CameraVectorWS"), "", look, "")
    own = g.code("return float3(R, G, B);", 3, **{c: number(g, "Own" + c, 1.0, use_custom_primitive_data=True, primitive_data_index=2 + i) for i, c in enumerate("RGB")})
    slots = dict(UV=uv, Look=look, Own=own, Broken=number(g, "Broken", 0.0, use_custom_primitive_data=True, primitive_data_index=1),
                 LitShare=number(g, "LitShare", 0.26), Glow=number(g, "Glow", 1.1))
    light = g.code(ROOM + "return Room;", 3, **slots)
    rough = g.code(ROOM + "return lerp(lerp(0.07, 0.16, H.z), 0.95, Hole);", 1, **slots)
    base = g.code(ROOM + "return lerp(float3(0.018, 0.022, 0.024), float3(0.36, 0.33, 0.28) * (0.6 + 0.5 * H.z), Covered) * (1.0 - Hole * 0.8);", 3, **slots)
    shine = g.code(ROOM + "return lerp(0.75, 0.05, Hole);", 1, **slots)
    # Old panes don't lie in one plane: each mirrors a slightly different piece of sky.
    tilt = g.code(ROOM + "return normalize(float3((H.xy - 0.5) * 0.035, 1.0));", 3, **slots)
    for node, prop in ((light, P.MP_EMISSIVE_COLOR), (rough, P.MP_ROUGHNESS), (base, P.MP_BASE_COLOR), (shine, P.MP_SPECULAR), (tilt, P.MP_NORMAL)):
        g.finish(node, "", prop)
    fade_mask(g)
    return g.save()


def light_material():
    g = Graph("/Game/City/Materials/M_Light", **USED)
    color = g.node("VectorParameter", parameter_name="Tint", default_value=unreal.LinearColor(1, 1, 1, 1))
    glow = g.code("return Color.rgb * Glow;", 3, Color=color, Glow=number(g, "Glow", 9.0))
    g.finish(glow, "", P.MP_EMISSIVE_COLOR)
    g.finish(color, "", P.MP_BASE_COLOR)
    fade_mask(g)
    return g.save()


def water_material():
    ripples = texture("T_Water_Normal.png", "/Game/City/Textures", "Normal")
    g = Graph("/Game/City/Materials/M_Water")
    time, world = g.node("Time"), g.node("WorldPosition")
    layers = []
    for tile, x, y in ((34.0, 0.012, 0.008), (11.0, -0.03, 0.021), (170.0, 0.003, -0.004)):
        where = g.code(f"return World.xy * 0.01 / {tile} + Time * float2({x}, {y});", 2, World=world, Time=time)
        one = picture(g, f"Ripples{int(tile)}", ripples, "Normal")
        g.join(where, "", one, "UVs")
        layers.append((one, "RGB"))
    normal = g.code("return normalize(float3(A.xy * 0.5 + B.xy * 0.35 + C.xy * 0.6, 1.4));", 3, A=layers[0], B=layers[1], C=layers[2])
    g.finish(normal, "", P.MP_NORMAL)
    color = g.node("Constant3Vector", constant=unreal.LinearColor(0.012, 0.022, 0.024, 1))
    g.finish(color, "", P.MP_BASE_COLOR)
    rough = g.node("Constant", r=0.09)
    g.finish(rough, "", P.MP_ROUGHNESS)
    return g.save()


def shadow_material():
    """The street under a falling building goes dark, with a hard edge to run for."""
    clouds = texture("T_Clouds.png", "/Game/City/Textures", "ORM")
    g = Graph("/Game/City/Materials/M_FallShadow", material_domain=unreal.MaterialDomain.MD_DEFERRED_DECAL, blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT)
    uv = g.node("TextureCoordinate")
    size = g.node("VectorParameter", parameter_name="Size", default_value=unreal.LinearColor(60, 30, 0, 0))
    noise = picture(g, "Clouds", clouds, "ORM")
    g.join(g.code("return UV * Size.yx / 22.0;", 2, UV=uv, Size=size), "", noise, "UVs")
    slots = dict(UV=uv, Size=size, Noise=(noise, "RGB"), Strength=number(g, "Strength", 0.7))
    edge = "float2 M = (0.5 - abs(UV - 0.5)) * Size.yx; float In = min(M.x, M.y) - Noise.x * 1.6;\n"
    dark = g.code(edge + "return saturate(In / 1.5) * Strength;", 1, **slots)
    color = g.code(edge + "return lerp(float3(0.10, 0.035, 0.012), float3(0.004, 0.004, 0.005), saturate(In / 2.2));", 3, **slots)
    g.finish(dark, "", P.MP_OPACITY)
    g.finish(color, "", P.MP_BASE_COLOR)
    g.finish(g.node("Constant", r=0.95), "", P.MP_ROUGHNESS)
    return g.save()


def rain_material():
    """Falling streaks on a cylinder round the camera, seen from inside."""
    g = Graph("/Game/City/Materials/M_Rain", blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, shading_model=unreal.MaterialShadingModel.MSM_UNLIT, two_sided=True)
    world, time = g.node("WorldPosition"), g.node("Time")
    drops = g.code(
        "float3 D = World - LWCToFloat(ResolvedView.WorldCameraOrigin); float R = Radius * 100.0; float A = atan2(D.y, D.x);\n"
        "float Cells = 620.0; float U = A / 6.2831853 * Cells + D.z / R * 5.0; float Row = floor(U); float H = frac(sin(Row * 91.7 + Radius) * 4375.5);\n"
        "float V = D.z / R * 4.5 + Time * (7800.0 / R) * (0.8 + 0.4 * H) + H * 17.0 + U * 0.03; float Drop = frac(sin(floor(V) * 13.1 + Row * 7.7) * 915.3);\n"
        "float Line = smoothstep(0.5, 0.42, abs(frac(U) - 0.5) * 6.0) * smoothstep(0.0, 0.5, frac(V)) * step(frac(V), 0.62) * step(0.55, Drop);\n"
        "return Line * Strength * 0.13 * (0.5 + H * 0.5) * saturate(1.4 - abs(D.z) / R);",
        1, World=world, Time=time, Radius=number(g, "Radius", 9.0), Strength=number(g, "Strength", 1.0))
    g.finish(drops, "", P.MP_OPACITY)
    g.finish(g.node("Constant3Vector", constant=unreal.LinearColor(0.34, 0.37, 0.42, 1)), "", P.MP_EMISSIVE_COLOR)
    return g.save()


def instance(name, parent, numbers=None, colors=None, pictures=None, flat=False, twin=True, masked=False):
    """A material instance, and for whatever can stand between the camera and a monster its see-through twin."""
    made = []
    for suffix in ("", "_Fade") if twin else ("",):
        path = f"/Game/City/Materials/MI_{name}{suffix}"
        one = assets.load_asset(path) if assets.does_asset_exist(path) else tools.create_asset(f"MI_{name}{suffix}", "/Game/City/Materials", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        lib.set_material_instance_parent(one, made[0] if suffix else parent)
        if suffix or masked:
            change = one.get_editor_property("base_property_overrides")
            change.set_editor_property("override_blend_mode", True)
            change.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
            one.set_editor_property("base_property_overrides", change)
        if not suffix:
            for key, value in (numbers or {}).items():
                lib.set_material_instance_scalar_parameter_value(one, key, value)
            for key, value in (colors or {}).items():
                lib.set_material_instance_vector_parameter_value(one, key, value)
            for key, value in (pictures or {}).items():
                lib.set_material_instance_texture_parameter_value(one, key, value)
            if flat:
                lib.set_material_instance_static_switch_parameter_value(one, "Flat", True)
        lib.update_material_instance(one)
        save(one)
        made.append(one)
    return made[0]


def linear(hexed):
    parts = [int(hexed[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return unreal.LinearColor(*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts], 1)


SLOTS = {}


def material_for(slot):
    """The material a model asks for by the name of its slot, made the first time it is needed."""
    slot = re.sub(r"\.\d+$", "", slot)
    if slot in SLOTS:
        return SLOTS[slot]
    name, _, tint = slot.partition("__")
    path = f"/Game/City/Materials/MI_{slot}"
    if assets.does_asset_exist(path):
        SLOTS[slot] = assets.load_asset(path)
        return SLOTS[slot]
    if name == "Light":
        SLOTS[slot] = instance(slot, unreal.load_asset("/Game/City/Materials/M_Light"), colors={"Tint": linear(tint or "FFFFFF")})
    elif name in TILES and tint:
        SLOTS[slot] = instance(slot, material_for(name), colors={"Tint": linear(tint)}, masked=name in LENS)
    else:
        raise RuntimeError(f"no material for slot {slot}")
    return SLOTS[slot]


def materials():
    grime = texture("T_Grime.png", "/Game/City/Textures", "ORM")
    sets = {name: {kind: texture(f"T_{name}_{kind}.png", "/Game/City/Textures", kind) for kind in ("Color", "Normal", "ORM")} for name in TILES}
    city = city_material(grime, sets["Concrete"])
    glass, water = glass_material(), water_material()
    light_material(), shadow_material(), rain_material()
    for name, images in sets.items():
        numbers = {"Tile": TILES[name], "Grime": GRIME.get(name, 1.0), "TintByBuilding": 1.0 if name in WALLS else 0.0}
        if name in LENS:
            numbers["LensRoom"], numbers["Foot"] = LENS[name], 0.0
        instance(name, city, numbers, pictures=images, masked=name in LENS)
        if name in ("Asphalt", "Sidewalk", "Cobble", "Dirt", "Grass", "Concrete"):
            instance(f"Ground_{name}", city, {**numbers, "IsGround": 1.0, "TintByBuilding": 0.0}, pictures=images, flat=True, twin=False)
    instance("Ground_Dock", city, {"Tile": 6, "Grime": 1.3, "IsGround": 1.0, "Wet": 0.9}, {"Tint": unreal.LinearColor(0.42, 0.41, 0.40, 1)}, sets["Concrete"], flat=True, twin=False)
    instance("Ground_Paint", city, {"Tile": 6, "Grime": 1.0, "IsGround": 1.0}, {"Tint": unreal.LinearColor(1.5, 1.45, 1.3, 1)}, sets["Asphalt"], flat=True, twin=False)
    lib.set_material_instance_vector_parameter_value(assets.load_asset("/Game/City/Materials/MI_Ground_Paint"), "Tint", unreal.LinearColor(5.5, 5.2, 4.6, 1))
    instance("Ground_PaintYellow", city, {"Tile": 6, "Grime": 1.0, "IsGround": 1.0}, {"Tint": unreal.LinearColor(5.5, 3.4, 0.7, 1)}, sets["Asphalt"], flat=True, twin=False)
    save(assets.load_asset("/Game/City/Materials/MI_Ground_Paint"))
    instance("Glass", glass)
    instance("Water", water, twin=False)


def model(file, folder, nanite=True):
    options = unreal.FbxImportUI()
    for key, value in dict(import_mesh=True, import_as_skeletal=False, import_materials=False, import_textures=False,
                           automated_import_should_detect_type=False, mesh_type_to_import=unreal.FBXImportType.FBXIT_STATIC_MESH).items():
        options.set_editor_property(key, value)
    data = options.get_editor_property("static_mesh_import_data")
    for key, value in dict(auto_generate_collision=False, build_nanite=nanite, combine_meshes=True, generate_lightmap_u_vs=False,
                           normal_import_method=unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS).items():
        data.set_editor_property(key, value)
    mesh = bring(file, folder, options, unreal.FbxFactory())
    slots = mesh.get_editor_property("static_materials")
    unreal.KaijuContentTools.set_materials(mesh, [material_for(str(slot.get_editor_property("imported_material_slot_name"))) for slot in slots])
    return mesh


def wanted(name):
    return not ONLY or name in ONLY or any(name.startswith(one) for one in ONLY)


def new_data(name, folder, kind):
    factory = unreal.DataAssetFactory()
    factory.set_editor_property("data_asset_class", kind)
    return tools.create_asset(name, folder, kind, factory)


def buildings():
    inside = material_for("Inside")
    found = 0
    for manifest in sorted(glob.glob(f"{CITY}/Buildings_*.json")):
        for one in json.load(open(manifest, encoding="utf-8")):
            name = one["name"]
            if not wanted(name):
                continue
            files = {part: f"SM_{name}{suffix}.fbx" for part, suffix in (("intact", ""), ("damaged", "_Damaged"), ("stump", "_Stump"), ("top", "_Top"))}
            if any(not os.path.exists(f"{CITY}/{file}") for file in files.values()):
                unreal.log_warning(f"KAIJU skipped {name}: models missing")
                continue
            folder = f"/Game/City/Buildings/{name}"
            if KEEP:
                parts = {part: assets.load_asset(f"{folder}/{file[:-4]}") for part, file in files.items()}
            else:
                parts = {part: save(model(file, folder)) for part, file in files.items()}
            path = f"/Game/City/Buildings/{name}/DA_{name}"
            data = assets.load_asset(path) if assets.does_asset_exist(path) else None
            if data is None:
                data = new_data(f"DA_{name}", folder, unreal.BuildingData)
            kind = {"Weak": unreal.BuildingClass.WEAK, "Medium": unreal.BuildingClass.MEDIUM, "Strong": unreal.BuildingClass.STRONG}[one["class"]]
            pieces = {"Weak": 44, "Medium": 72, "Strong": 100}[one["class"]]
            debris = data.get_editor_property("debris") if KEEP else None
            if debris is None:
                debris = unreal.KaijuContentTools.make_debris(parts["top"], inside, f"{folder}/GC_{name}", pieces, 100 + found)
                if debris is None:
                    raise RuntimeError(f"no debris for {name}")
                save(debris)
            tiers = []
            for box in one["tiers"]:
                tier = unreal.BuildingTier()
                tier.set_editor_property("size", unreal.Vector2D(box[0], box[1]))
                tier.set_editor_property("bottom", box[2])
                tier.set_editor_property("top", box[3])
                tier.set_editor_property("center", unreal.Vector2D(box[4] if len(box) > 4 else 0, -box[5] if len(box) > 5 else 0))
                tiers.append(tier)
            holes = []
            for x, y, z, rx, ry, rz in one["holes"]:
                hole = unreal.BuildingHole()
                hole.set_editor_property("middle", unreal.Vector(x, -y, z))
                hole.set_editor_property("reach", unreal.Vector(rx, ry, rz))
                holes.append(hole)
            for key, value in {"class": kind, "height": one["height"], "size": unreal.Vector2D(*one["size"]), "cut": one["cut"], "tiers": tiers,
                               "holes": holes, "debris": debris, **parts}.items():
                data.set_editor_property(key, value)
            save(data)
            found += 1
    unreal.log(f"KAIJU {found} buildings")


def dockside():
    """Cranes and sheds fall over like buildings. They have no broken versions: they go down whole."""
    inside = material_for("Inside")
    for name, height, size, tiers in (("Crane", 60, (30, 21), [(30, 21, 0, 43), (12, 9, 43, 60)]), ("Shed", 13, (41, 19), [(41, 19, 0, 13)])):
        mesh = assets.load_asset(f"/Game/City/Props/SM_{name}")
        folder = f"/Game/City/Buildings/{name}"
        path = f"{folder}/DA_{name}"
        data = assets.load_asset(path) if assets.does_asset_exist(path) else new_data(f"DA_{name}", folder, unreal.BuildingData)
        debris = save(unreal.KaijuContentTools.make_debris(mesh, inside, f"{folder}/GC_{name}", 26, 7))
        boxes = []
        for width, depth, low, high in tiers:
            tier = unreal.BuildingTier()
            for key, value in dict(size=unreal.Vector2D(width, depth), bottom=low, top=high).items():
                tier.set_editor_property(key, value)
            boxes.append(tier)
        for key, value in {"class": unreal.BuildingClass.WEAK, "height": height, "size": unreal.Vector2D(*size), "cut": 0.8, "tiers": boxes,
                           "intact": mesh, "damaged": mesh, "top": mesh, "stump": None, "debris": debris}.items():
            data.set_editor_property(key, value)
        save(data)


def props():
    kept = {"SM_Rubble", "SM_Chunk"}
    names = {os.path.basename(f)[:-4] for f in glob.glob(f"{CITY}/SM_*.fbx")}
    for manifest in glob.glob(f"{CITY}/Buildings_*.json"):
        for one in json.load(open(manifest, encoding="utf-8")):
            names -= {f"SM_{one['name']}{suffix}" for suffix in ("", "_Damaged", "_Stump", "_Top")}
    for name in sorted(names):
        if not wanted(name) or re.search(r"_(Damaged|Stump|Top)$", name) or f"SM_{name[3:]}_Top" in names:
            continue
        mesh = model(name + ".fbx", "/Game/City/Props")
        if not any(name.startswith(k) for k in kept) and not name.startswith(("SM_Skyline", "SM_Bridge")):
            unreal.KaijuContentTools.box_around(mesh)
        save(mesh)


def sounds():
    for file in sorted(glob.glob(f"{CITY}/S_*.wav")):
        name = os.path.basename(file)
        sound = bring(name, "/Game/City/Sounds")
        if name.endswith("_Loop.wav"):
            sound.set_editor_property("looping", True)
        save(sound)


def sound_set(pattern):
    names = sorted(n for n in assets.list_assets("/Game/City/Sounds", False) if re.search(rf"/S_{pattern}\.", n))
    made = unreal.SoundSet()
    made.set_editor_property("sounds", [assets.load_asset(n) for n in names])
    if not names:
        unreal.log_warning(f"KAIJU no sounds {pattern}")
    return made


def data():
    path = "/Game/City/DA_City"
    if assets.does_asset_exist(path):
        city = assets.load_asset(path)
    else:
        city = new_data("DA_City", "/Game/City", unreal.CityData)
    city.set_editor_property("rubble_meshes", [m for m in (assets.load_asset(f"/Game/City/Props/SM_Rubble_{i}") for i in range(1, 6) if assets.does_asset_exist(f"/Game/City/Props/SM_Rubble_{i}")) if m])
    city.set_editor_property("shadow_material", assets.load_asset("/Game/City/Materials/M_FallShadow"))
    for key, pattern in dict(light_wall="Wall_Light_\\d", heavy_wall="Wall_Heavy_\\d", glass="Glass_\\d", groan="Groan_\\d", fall="Fall_\\d",
                             small_collapse="Collapse_Small_\\d", medium_collapse="Collapse_Medium_\\d", large_collapse="Collapse_Large_\\d", rebuild="Rebuild", car="Car_\\d", splash="Splash_\\d").items():
        city.set_editor_property(key + "_sounds", sound_set(pattern))
    save(city)


for part in PARTS:
    {"Materials": materials, "Buildings": buildings, "Props": props, "Docks": dockside, "Sounds": sounds, "Data": data}[part]()
unreal.log("KAIJU city ready")
