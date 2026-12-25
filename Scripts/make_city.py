"""Brings the city from Art/Generated/City into Unreal: textures, materials, buildings with their debris, props, sounds and data.

Run the make_city_*.py scripts in Scripts/art first. KAIJU_CITY=Materials,Green,Buildings,Props,Docks,Sounds,Data does only those parts
(Green: the materials of trees, park rock and lawn); KAIJU_CITY_ONLY=Tenement_A,SM_Cab only those models. KAIJU_KEEP_MODELS=1 leaves the
models of the buildings and their debris as they are. Files that are missing are skipped and said so.
"""
import glob
import json
import math
import os
import re
import sys
import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kaiju_tools
from kaiju_tools import *

kaiju_tools.SOURCE = CITY = GENERATED + "/City"
PARTS = [p for p in os.environ.get("KAIJU_CITY", "Materials,Green,Buildings,Props,Docks,Sounds,Data").split(",") if p]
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
# Trees move in the wind, more in a storm, see wind(). Their shadows don't: StreetProps.cpp sees to that, or they would cost 0.4 ms in the park.
SWAYS = True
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
    # Seen from afar the same patches would lie on the ground in rows. Larger ones, turned a little, take their place there.
    far = picture(g, "GrimeMap", grime_image, "ORM")
    g.join(g.code("return float2(UV.x * 0.829 + UV.y * 0.559, UV.y * 0.829 - UV.x * 0.559) / 171.0;", 2, UV=ground), "", far, "UVs")
    dirt = g.node("StaticSwitchParameter", parameter_name="Flat", default_value=False)
    g.join(g.code("return lerp(Near, Far, smoothstep(80.0, 260.0, Depth * 0.01));", 3, Near=(grime, "RGB"), Far=(far, "RGB"), Depth=g.node("PixelDepth")), "", dirt, "True")
    g.join(grime, "RGB", dirt, "False")

    tint = g.node("VectorParameter", parameter_name="Tint", default_value=unreal.LinearColor(1, 1, 1, 1))
    own = g.code("return float3(R, G, B);", 3, **{c: number(g, "Own" + c, 1.0, use_custom_primitive_data=True, primitive_data_index=2 + i) for i, c in enumerate("RGB")})
    up = g.node("VertexNormalWS")
    share = number(g, "TintByBuilding", 0.0)
    amount = number(g, "Grime", 1.0)
    shown = g.code(
        "// Whatever no building tints, like bricks on a heap or the stone of a quay, has zeros there. That means its own colour, not black.\n"
        "float3 C = Albedo * Tint.rgb * lerp(1.0, any(Own) ? Own : 1.0, Share);\n"
        "// Big soft patches, water streaks down the walls, and dust settled on whatever faces up.\n"
        "float Top = saturate(Up.z * 1.6 - 0.6);\n"
        "float Patch = lerp(1.18, 0.68, Dirt.x);\n"
        "float Streak = lerp(1.0, 0.62, smoothstep(0.45, 0.95, Dirt.y) * (1.0 - Top));\n"
        "C *= lerp(1.0, Patch * Streak, Amount);\n"
        "return lerp(C, C * 0.6 + float3(0.11, 0.10, 0.085), Top * 0.35 * Amount * (1.0 - Ground));",
        3, Albedo=(color, "RGB"), Tint=(tint, ""), Own=own, Share=share, Up=up, Dirt=(dirt, ""), Amount=amount, Ground=number(g, "IsGround", 0.0))
    g.finish(shown, "", P.MP_BASE_COLOR)
    bumpy = g.code("return normalize(float3(N.xy * Strength, N.z));", 3, N=(normal, "RGB"), Strength=number(g, "Bumps", 1.0))
    g.finish(bumpy, "", P.MP_NORMAL)
    wet = g.code("float Puddle = Ground * smoothstep(0.52, 0.72, 1.0 - Dirt.x) * Wet; return saturate(lerp(M.y * (1.0 + 0.15 * (Dirt.z - 0.5)), 0.12, Puddle));",
                 1, M=(orm, "RGB"), Dirt=(dirt, ""), Ground=number(g, "IsGround", 0.0), Wet=number(g, "Wet", 0.6))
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


def near_lens(g, room, leaf=None, thick=None):
    """Opacity of a tree that gives way to the lens piece by piece, never as a cloud of dots: leaves go one by one, those next to the lens
    before all others, and twigs, limbs and trunk go with the last of them, so that no bare tree is left standing. `leaf` is the number of a
    leaf (0 to 1), `thick` how thick wood is. How near a tree is counts from the line of its trunk, whether it stands or lies. Shadows stay whole."""
    ends = []
    for height in (0, 1000):
        end = g.node("TransformPosition", transform_source_type=unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_INSTANCE,
                     transform_type=unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_WORLD)
        g.join(g.node("Constant3Vector", constant=unreal.LinearColor(0, 0, height, 0)), "", end, "")
        ends.append(end)
    size = number(g, "LensRoom", room)
    tree = g.code("float3 Trunk = LWCToFloat(Top) - LWCToFloat(Foot); float3 Eye = LWCToFloat(ResolvedView.WorldCameraOrigin) - LWCToFloat(Foot);\n"
                  "return Room < 1.0 ? 1.0 : smoothstep(15.0, 20.0, length(Eye - Trunk * saturate(dot(Eye, Trunk) / dot(Trunk, Trunk))) * 0.01);", 1, Foot=ends[0], Top=ends[1], Room=size)
    left = g.code("return Room < 1.0 ? 1.0 : min(Tree, smoothstep(Room * 0.5, Room, distance(LWCToFloat(World), LWCToFloat(ResolvedView.WorldCameraOrigin)) * 0.01));", 1,
                  World=g.node("WorldPosition"), Tree=tree, Room=size)
    if leaf:
        seen = g.code("return Left > Own * 0.98 + 0.01 ? 1.0 : 0.0;", 1, Left=left, Own=leaf)
    else:
        # The trunk goes within half a metre: a post that one can look through is worse than one that is there or not.
        dither = g.node("MaterialFunctionCall")
        dither.set_material_function(unreal.load_asset("/Engine/Functions/Engine_MaterialFunctions02/Utility/DitherTemporalAA"))
        g.join(g.code("return saturate(Tree / 0.03);", 1, Tree=tree), "", dither, lib.get_material_expression_input_names(dither)[0])
        seen = g.code("return Thick > 0.6 ? Dither : Left > 0.07 - 0.1 * Thick ? 1.0 : 0.0;", 1, Thick=thick, Dither=dither, Left=left)
    shadow = g.node("ShadowReplace")
    g.join(seen, "", shadow, "Default")
    g.join(g.node("Constant", r=1.0), "", shadow, "Shadow")
    g.finish(shadow, "", P.MP_OPACITY_MASK)


def wind(g, leaf=None):
    """Trees give way to the wind: the trunk bends, limbs rock, each tree in its own time, and leaves tremble; gusts run across the city.
    A storm dims the sun (KaijuSky), and that is how a material learns of it. Shadows stay as they are when nothing moves."""
    g.material.set_editor_property("max_world_position_offset_displacement", 90.0 if SWAYS else 0.0)
    if not SWAYS:
        return
    places = [g.node("TransformPosition", transform_source_type=unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_INSTANCE,
                     transform_type=unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_WORLD) for _ in range(2)]
    for place, height in zip(places, (0, 100)):
        g.join(g.node("Constant3Vector", constant=unreal.LinearColor(0, 0, height, 0)), "", place, "")
    more = dict(Leaf=leaf) if leaf else {}
    moved = g.code(
        "float3 P = (LWCToFloat(World) - LWCToFloat(Foot)) * 0.01, Up = normalize(LWCToFloat(Top) - LWCToFloat(Foot)); float2 At = LWCToFloat(Foot).xy * 0.01;\n"
        "float High = max(dot(P, Up), 0.0), Wide = length(P - Up * High), Own = frac(dot(At, float2(0.137, 0.371))) * 6.28;\n"
        "float Storm = saturate((1.0 - dot(View.AtmosphereLightIlluminanceOuterSpace[0].rgb, float3(0.2126, 0.7152, 0.0722)) / 8.0) / 0.78);\n"
        "float Late = Time - dot(At, float2(0.95, 0.31)) / 14.0;\n"
        "float Blow = lerp(0.35, 1.7, Storm) * (0.60 + 0.25 * sin(Late * 0.83) + 0.15 * sin(Late * 1.91 + 1.0));\n"
        "// One that lies on the ground doesn't bend any more.\n"
        "float3 Move = float3(0.95, 0.31, 0.0) * 0.0016 * High * High * saturate(Up.z * 3.0 - 2.0) * (0.75 + 0.25 * sin(Time * 1.7 + Own));\n"
        "Move += sin(Time * float3(2.1, 1.7, 2.6) + Own + P.yzx * 1.3 + P.zxy * 0.7) * 0.06 * saturate(Wide * 0.4) * saturate(High * 0.4);\n"
        + ("Move += sin(Time * (6.0 + 5.0 * Leaf) + Leaf * float3(97.0, 61.0, 43.0)) * 0.018;\n" if leaf else "") +
        "return Move * Blow * 100.0;", 3, World=g.node("WorldPosition", world_position_shader_offset=unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS),
        Foot=places[0], Top=places[1], Time=g.node("Time"), **more)
    shadow = g.node("ShadowReplace")
    g.join(moved, "", shadow, "Default")
    g.join(g.node("Constant3Vector", constant=unreal.LinearColor(0, 0, 0, 0)), "", shadow, "Shadow")
    sways = g.node("StaticSwitchParameter", parameter_name="Sways", default_value=False)
    g.join(shadow, "", sways, "True")
    g.join(g.node("Constant3Vector", constant=unreal.LinearColor(0, 0, 0, 0)), "", sways, "False")
    g.finish(sways, "", P.MP_WORLD_POSITION_OFFSET)


def leaf_material(sheet):
    """Light shines through leaves. Corner colours: a number for each leaf, how much sky it sees, how far it has turned yellow. See city_trees_kit.py."""
    g = Graph("/Game/City/Materials/M_Leaf", **USED, two_sided=True, blend_mode=unreal.BlendMode.BLEND_MASKED, tangent_space_normal=False,
              shading_model=unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)
    leaf, image, side = g.node("VertexColor"), picture(g, "Sheet", sheet, "ORM"), g.node("TwoSidedSign")
    colors = {name: g.node("VectorParameter", parameter_name=name, default_value=linear(value)) for name, value in (("Fresh", "5B6B2C"), ("Turned", "B08A2E"), ("Shine", "C9C85A"))}
    slots = dict(Own=(leaf, "R"), Sky=(leaf, "G"), Old=(leaf, "B"), Sheet=(image, "RGB"), Side=side, **colors)
    look = ("float3 Dice = frac(Own * float3(7.13, 13.71, 29.37));\n"
            "float3 C = Fresh.rgb * lerp(0.74, 1.24, Dice.x) * lerp(float3(0.90, 1.0, 1.10), float3(1.14, 1.0, 0.74), Dice.y);\n"
            "C = lerp(C, Turned.rgb * lerp(0.8, 1.15, Dice.x), saturate(Old * 1.1 + Dice.z * 0.10));\n"
            "C = lerp(C, float3(0.17, 0.105, 0.045), Sheet.b * 0.85);\n")
    # The underside is paler and duller. Deep inside, leaves are darker and fewer colours get through.
    face = g.code(look + "C = Side < 0.0 ? lerp(C, dot(C, 0.45) * float3(0.95, 1.05, 0.80), 0.45) : C;\nreturn C * 2.0 * Sheet.r * lerp(0.62, 1.0, smoothstep(0.05, 0.6, Sky));", 3, **slots)
    through = g.code(look + "return saturate(C * Shine.rgb * 4.2 * Sheet.g);", 3, **slots)
    g.finish(face, "", P.MP_BASE_COLOR)
    g.finish(through, "", P.MP_SUBSURFACE_COLOR)
    # The normal of the crown, the same on both sides of a leaf, but never turned away from the eye.
    turned = g.code("float Off = dot(N, V); return normalize(N + V * max(0.0, 0.12 - Off));", 3, N=g.node("VertexNormalWS"), V=g.node("CameraVectorWS"))
    g.finish(turned, "", P.MP_NORMAL)
    g.finish(g.code("return Side < 0.0 ? 0.80 : lerp(0.50, 0.68, frac(Own * 5.3));", 1, Own=(leaf, "R"), Side=side), "", P.MP_ROUGHNESS)
    g.finish(g.node("Constant", r=0.35), "", P.MP_SPECULAR)
    g.finish(g.code("return lerp(0.30, 1.0, smoothstep(0.0, 0.75, Sky));", 1, Sky=(leaf, "G")), "", P.MP_AMBIENT_OCCLUSION)
    g.finish(number(g, "Thick", 0.45), "", P.MP_OPACITY)
    near_lens(g, LENS["Leaves"], leaf=(leaf, "R"))
    wind(g, leaf=(leaf, "R"))
    return g.save()


def bark_material(first):
    """Corner colours: a number for each branch, how much sky it sees, whether it is dead, how thick it is."""
    g = Graph("/Game/City/Materials/M_Bark", **USED, blend_mode=unreal.BlendMode.BLEND_MASKED)
    wood = g.node("VertexColor")
    color, normal, orm = (picture(g, name, first[name], name) for name in ("Color", "Normal", "ORM"))
    twig = g.node("VectorParameter", parameter_name="Twig", default_value=linear("5A4E3E"))
    tint = g.node("VectorParameter", parameter_name="Tint", default_value=unreal.LinearColor(1, 1, 1, 1))
    slots = dict(Thick=(wood, "A"), Dead=(wood, "B"), Sky=(wood, "G"))
    g.finish(g.code("float3 C = lerp(Twig.rgb, Bark * Tint.rgb, smoothstep(0.06, 0.30, Thick));\nC = lerp(C, float3(0.17, 0.155, 0.135), Dead > 0.6 ? 0.7 : 0.0);\n"
                    "return C * lerp(0.6, 1.0, smoothstep(0.05, 0.6, Sky));", 3, Bark=(color, "RGB"), Twig=twig, Tint=tint, **slots), "", P.MP_BASE_COLOR)
    g.finish(g.code("return normalize(float3(N.xy * smoothstep(0.03, 0.25, Thick), N.z));", 3, N=(normal, "RGB"), Thick=(wood, "A")), "", P.MP_NORMAL)
    g.finish(orm, "G", P.MP_ROUGHNESS)
    g.finish(g.code("return M.r * lerp(0.35, 1.0, smoothstep(0.0, 0.7, Sky));", 1, M=(orm, "RGB"), Sky=(wood, "G")), "", P.MP_AMBIENT_OCCLUSION)
    near_lens(g, LENS["Leaves"], thick=(wood, "A"))
    wind(g)
    return g.save()


def lawn_material(images, litter, clouds):
    """The ground of the park, painted by where it lies: a trodden lawn, thin in places, gravel paths between their kerbs, fallen leaves in
    drifts. Corner colours take grass away and add leaves (white: neither), so that the beds under the trees run into the lawn without a seam."""
    g = Graph("/Game/City/Materials/M_Lawn", **USED, tangent_space_normal=False)
    world = g.node("WorldPosition")

    def at(tile, turn=0.0):
        c, s = math.cos(turn), math.sin(turn)
        return g.code(f"float2 P = World.xy * 0.01; return float2(P.x * {c:.5f} - P.y * {s:.5f}, P.x * {s:.5f} + P.y * {c:.5f}) / {tile};", 2, World=world)

    def seen(name, image, kind, where):
        one = picture(g, name, image, kind)
        g.join(where, "", one, "UVs")
        return one
    lawn_at, stones_at = at(2.0), at(2.3)
    leaves = seen("Litter", litter, "Color", at(3.0, 0.35))
    # The same turf lies there twice, turned and in another size, so that nobody finds the pattern again.
    slots = dict(Grass=(seen("LawnColor", images["Lawn"]["Color"], "Color", lawn_at), "RGB"), Again=(seen("LawnAgain", images["Lawn"]["Color"], "Color", at(3.1, 2.2)), "RGB"),
                 Dirt=(seen("DirtColor", images["Dirt"]["Color"], "Color", at(TILES["Dirt"], 0.6)), "RGB"), Stones=(seen("GravelColor", images["Gravel"]["Color"], "Color", stones_at), "RGB"),
                 Wide=(seen("Wide", clouds, "ORM", at(71.0, 0.2)), "R"), Near=(seen("Near", clouds, "ORM", at(11.0, 1.1)), "R"), Leaf=(leaves, "RGB"), Number=(leaves, "A"),
                 World=world, Kept=(g.node("VertexColor"), "RGB"), Middle=g.node("VectorParameter", parameter_name="Middle", default_value=unreal.LinearColor(90, -55, 2.6, 0)))
    where = ("float2 Q = abs(World.xy * 0.01 - Middle.xy); float Edge = min(Q.x, Q.y) - Middle.z;\n"
             "float3 Turf = lerp(Grass, Again, smoothstep(0.35, 0.65, Near)); float Blades = saturate(dot(Turf, 1.9));\n"
             "float Path = 1.0 - smoothstep(-0.03, 0.03, Edge), Rim = exp(-abs(Edge) / 0.25);\n"
             "float Worn = 0.70 * exp(-max(Edge, 0.0) / 0.45) * smoothstep(0.35, 0.75, Near) + 0.62 * smoothstep(0.62, 0.86, Wide * 0.62 + Near * 0.5) + 1.25 * (1.0 - Kept.r);\n"
             "float Bare = max(Path, smoothstep(0.42, 0.92, Worn + (0.5 - Blades) * 0.5));\n"
             "// The wind sweeps leaves together, in hollows and along the kerbs, and leaves the rest nearly clean.\n"
             "float Fallen = saturate(0.02 + 0.36 * smoothstep(0.50, 0.90, Near) * smoothstep(0.30, 0.75, Wide) + 0.34 * Rim * smoothstep(0.25, 0.65, Near) + 0.80 * (1.0 - Kept.g));\n"
             "float Lies = smoothstep(-0.07, 0.07, Number - 1.0 + Fallen) * step(0.05, Number);\n")
    # Further away the numbers of the leaves have run together. There the ground takes on their colour instead.
    leaves_far = "float Far = 0.32 * Fallen * smoothstep(18.0, 45.0, distance(World, LWCToFloat(ResolvedView.WorldCameraOrigin)) * 0.01);\n"
    color = g.code(where + leaves_far + "float3 Green = Turf * lerp(float3(0.96, 1.00, 0.84), float3(1.42, 1.20, 0.88), Wide) * lerp(0.86, 1.14, Near);\n"
                   "// From above one looks into the dark between the blades, from the side only at their tips.\n"
                   "Green *= lerp(0.86, 1.28, (1.0 - Look.z) * (1.0 - Look.z));\n"
                   "float3 Gravel = Stones * lerp(0.80, 1.16, saturate(dot(Dirt, 2.4))) * lerp(0.90, 1.08, Near) * lerp(0.66, 1.0, smoothstep(0.0, 1.1, -Edge));\n"
                   "float3 Earth = lerp(Dirt * float3(0.86, 0.80, 0.72), Gravel, Path);\n"
                   "return lerp(lerp(lerp(Green, Earth, Bare), float3(0.24, 0.13, 0.04), Far), Leaf * lerp(0.65, 0.95, Wide), Lies);", 3, Look=g.node("CameraVectorWS"), **slots)
    g.finish(color, "", P.MP_BASE_COLOR)
    g.finish(g.code(where + "return lerp(lerp(0.86, 0.95, Bare), 0.72, Lies);", 1, **slots), "", P.MP_ROUGHNESS)
    # Texture lies flat on the world and is not turned here, so its slopes can be added to the ground's own.
    bumps = {f"{name}Normal": (seen(f"{name}Normal", images[name]["Normal"], "Normal", spot), "RGB") for name, spot in (("Lawn", lawn_at), ("Gravel", stones_at))}
    g.finish(g.code(where + "float2 Slope = lerp(LawnNormal.xy * 0.7, GravelNormal.xy, Bare) * (1.0 - 0.6 * Lies); return normalize(Up + float3(Slope, 0.0));", 3,
                    Up=g.node("VertexNormalWS"), **bumps, **slots), "", P.MP_NORMAL)
    g.finish(g.node("Constant", r=0.3), "", P.MP_SPECULAR)
    return g.save()


def rock_material(images, grass):
    """Schist with moss in its hollows and earth at its foot. Corner colours: how far a spot stands out, moss, earth, fresh breaks."""
    g = Graph("/Game/City/Materials/M_Rock", **USED)
    spot, world = g.node("VertexColor"), g.node("WorldPosition")
    color, normal, orm = (picture(g, name, images[name], name) for name in ("Color", "Normal", "ORM"))
    green = picture(g, "Moss", grass, "Color")
    g.join(g.code("return World.xy * 0.004;", 2, World=world), "", green, "UVs")
    slots = dict(Stone=(color, "RGB"), Moss=(green, "RGB"), Spot=(spot, "RGB"), Fresh=(spot, "A"), M=(orm, "RGB"))
    # Moss takes the low spots of the texture first, and so gets a crisp, ragged rim.
    where = "float Low = saturate(1.35 - M.r - dot(Stone, 0.6)); float Mossy = smoothstep(0.46, 0.60, Spot.g * 0.85 + Low * 0.35); float Earth = smoothstep(0.40, 0.75, Spot.b * 0.8 + Low * 0.3);\n"
    g.finish(g.code(where + "float3 C = Stone * lerp(float3(1.18, 1.16, 1.10), float3(1.02, 0.99, 0.95), Fresh) * lerp(1.18, 0.62, smoothstep(0.40, 0.95, Spot.r));\n"
                    "C = lerp(C, float3(0.085, 0.066, 0.045) * (0.7 + Stone * 2.0), Earth * 0.85);\nreturn lerp(C, Moss * float3(1.05, 1.25, 0.55), Mossy * 0.88);", 3, **slots), "", P.MP_BASE_COLOR)
    g.finish(g.code(where + "return lerp(M.g, 0.95, max(Mossy, Earth));", 1, **slots), "", P.MP_ROUGHNESS)
    g.finish(g.code("return M.r * lerp(1.0, 0.45, smoothstep(0.5, 1.0, Spot.r));", 1, M=(orm, "RGB"), Spot=(spot, "RGB")), "", P.MP_AMBIENT_OCCLUSION)
    g.finish(g.code(where + "return normalize(float3(N.xy * lerp(1.25, 0.5, Mossy), N.z));", 3, N=(normal, "RGB"), **slots), "", P.MP_NORMAL)
    return g.save()


# What each kind of leaf looks like: fresh, turned, the light that shines through, and the lens room, which only trees need.
LEAF_COLORS = dict(
    Plane=("55662A", "A8842F", "D2CC5A", LENS["Leaves"]), Elm=("47591F", "B08D2C", "C6CC50", LENS["Leaves"]),
    Locust=("8A8C30", "C9A635", "EAD660", LENS["Leaves"]), Pear=("3F5423", "9E5A28", "B8C44C", LENS["Leaves"]),
    Grass=("4C5C25", "85763E", "A9B44C", 0), Privet=("6F8340", "A28F46", "B9C356", 0), Spindle=("6B4A32", "87482E", "C98048", 0), Fallen=("A9812F", "6A4424", "D8A845", 0))
BARKS = dict(Plane=("BarkPlane", "6A6048", LENS["Leaves"]), Elm=("BarkElm", "564A3C", LENS["Leaves"]), Shrub=("BarkElm", "5E5344", 0))


def green():
    """Everything that grows, and the ground of the park."""
    def images(name, kinds=("Color", "Normal", "ORM")):
        return {kind: texture(f"T_{name}_{kind}.png", "/Game/City/Textures", kind) for kind in kinds}

    def there(name):
        return {kind: assets.load_asset(f"/Game/City/Textures/T_{name}_{kind}") for kind in ("Color", "Normal", "ORM")}

    def grown(name, parent, room, colors, pictures=None):
        one = instance(name, parent, {"LensRoom": room}, colors, pictures, twin=False)
        if SWAYS and room > 0:                                   # shrubs and grass are too low for the wind
            lib.set_material_instance_static_switch_parameter_value(one, "Sways", True)
            lib.update_material_instance(one)
            save(one)
    leaf = leaf_material(texture("T_Foliage.png", "/Game/City/Textures", "ORM"))
    for name, (fresh, turned, shine, room) in LEAF_COLORS.items():
        grown(f"Leaf_{name}", leaf, room, {"Fresh": linear(fresh), "Turned": linear(turned), "Shine": linear(shine)})
    barks = {name: images(name) for name in ("BarkPlane", "BarkElm")}
    bark = bark_material(barks["BarkElm"])
    for name, (image, twig, room) in BARKS.items():
        grown(f"Bark_{name}", bark, room, {"Twig": linear(twig)}, barks[image])
    ground = {"Dirt": there("Dirt"), "Lawn": images("Lawn", ("Color", "Normal")), "Gravel": images("Gravel", ("Color", "Normal"))}
    instance("Lawn", lawn_material(ground, texture("T_Litter.png", "/Game/City/Textures", "Color"), assets.load_asset("/Game/City/Textures/T_Clouds")), twin=False)
    instance("Schist", rock_material(images("Schist"), there("Grass")["Color"]), twin=False)
    # Kerbs belong to no building that could tint them.
    instance("Granite", assets.load_asset("/Game/City/Materials/MI_Limestone"), {"TintByBuilding": 0.0}, {"Tint": linear("A39E94")}, twin=False)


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


# These carry corner colours, and leaves that must not thin out far away.
GROWN = ("SM_Tree", "SM_Shrub", "SM_Tufts", "SM_Rock")


def model(file, folder, nanite=True):
    grown = file.startswith(GROWN)
    options = unreal.FbxImportUI()
    for key, value in dict(import_mesh=True, import_as_skeletal=False, import_materials=False, import_textures=False,
                           automated_import_should_detect_type=False, mesh_type_to_import=unreal.FBXImportType.FBXIT_STATIC_MESH).items():
        options.set_editor_property(key, value)
    data = options.get_editor_property("static_mesh_import_data")
    for key, value in dict(auto_generate_collision=False, build_nanite=nanite, combine_meshes=True, generate_lightmap_u_vs=False,
                           normal_import_method=unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS).items():
        data.set_editor_property(key, value)
    if grown:
        # Corner colours only come in with a new mesh. Over an old one the importer leaves them out, whatever the options say.
        data.set_editor_property("vertex_color_import_option", unreal.VertexColorImportOption.REPLACE)
        if assets.does_asset_exist(f"{folder}/{file[:-4]}"):
            assets.delete_asset(f"{folder}/{file[:-4]}")
    mesh = bring(file, folder, options, unreal.FbxFactory())
    if grown:
        # Far away a crown keeps as much leaf as it has, instead of thinning out.
        settings = mesh.get_editor_property("nanite_settings")
        settings.set_editor_property("shape_preservation", unreal.NaniteShapePreservation.PRESERVE_AREA)
        mesh.set_editor_property("nanite_settings", settings)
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
    {"Materials": materials, "Green": green, "Buildings": buildings, "Props": props, "Docks": dockside, "Sounds": sounds, "Data": data}[part]()
unreal.log("KAIJU city ready")
