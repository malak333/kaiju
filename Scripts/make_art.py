"""Brings the models, textures and sounds from Art/Generated into Unreal and hands them to the monsters and the effects.

Run the scripts in Scripts/art first, and make_content.py. Needs a renderer: -AllowCommandletRendering and no -nullrhi.
KAIJU_ART=Golem,Fenrir,Sounds,Dust,Spray,Fire,Cracks does only those parts. A part whose files are missing is skipped and said so.
KAIJU_ART_FROM=<folder> takes the files from somewhere else.
"""
import glob
import os
import sys
import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kaiju_tools import *

PARTS = [p for p in os.environ.get("KAIJU_ART", "Golem,Fenrir,Sounds,Dust,Spray,Fire,Cracks").split(",") if p]


# A coat is no hard skin, and a low sun would make straw of it. Straight is what comes back of a light that falls straight in and gets lost between the
# hairs, the gold of the evening first. Airy is what more it gets of the sky, which shines in from all sides. Shine is little, for hairs hide one another.
COAT = dict(Fenrir=dict(Straight=(0.26, 0.38, 0.66), Airy=0.4, Shine=0.12))


def body_material():
    g = Graph("/Game/Monsters/M_Body", two_sided=False, used_with_skeletal_mesh=True)
    samples = {}
    for name, kind, default in (("Color", "SAMPLERTYPE_COLOR", "/Engine/EngineResources/WhiteSquareTexture"),
                                ("Normal", "SAMPLERTYPE_NORMAL", "/Engine/EngineMaterials/DefaultNormal"),
                                ("ORM", "SAMPLERTYPE_MASKS", None)):
        samples[name] = g.node("TextureSampleParameter2D", parameter_name=name)
        if default:
            samples[name].set_editor_property("texture", unreal.load_asset(default))
        samples[name].set_editor_property("sampler_type", getattr(unreal.MaterialSamplerType, kind))
    own = [f"/Game/Monsters/{name}/T_{name}_ORM" for name in ("Golem", "Fenrir")]
    samples["ORM"].set_editor_property("texture", assets.load_asset(next(path for path in own if assets.does_asset_exist(path))))
    # Eyes, teeth and claws are no coat, and a nose and scars are half of one.
    coat = g.code("return saturate((Rough - 0.6) / 0.15);", 1, Rough=(samples["ORM"], "G"))
    color, skin = (samples["Color"], "RGB"), g.node("VertexNormalWS")
    straight = g.node("VectorParameter", parameter_name="Straight", default_value=unreal.LinearColor(1, 1, 1, 1))
    airy, shine = (g.node("ScalarParameter", parameter_name=name, default_value=value) for name, value in (("Airy", 0.0), ("Shine", 0.5)))
    sky = g.node("SkyLightEnvMapSample")
    g.join(skin, "", sky, "Direction")
    g.join(g.node("Constant", r=1.0), "", sky, "Roughness")
    g.finish(g.code("return Color * lerp(1.0, Straight.rgb, Coat * saturate(dot(Skin, Sun)));", 3, Color=color, Straight=straight, Coat=coat, Skin=skin,
                    Sun=g.node("SkyAtmosphereLightDirection")), "", P.MP_BASE_COLOR)
    g.finish(g.code("return Color * Sky * Airy * Coat;", 3, Color=color, Sky=sky, Airy=airy, Coat=coat), "", P.MP_EMISSIVE_COLOR)
    g.finish(g.code("return lerp(0.5, Shine, Coat);", 1, Shine=shine, Coat=coat), "", P.MP_SPECULAR)
    g.finish(samples["Normal"], "RGB", P.MP_NORMAL)
    g.finish(samples["ORM"], "R", P.MP_AMBIENT_OCCLUSION)
    g.finish(samples["ORM"], "G", P.MP_ROUGHNESS)
    g.finish(samples["ORM"], "B", P.MP_METALLIC)
    return g.save()


def monster(name):
    folder = f"/Game/Monsters/{name}"
    files = [f"SK_{name}.fbx"] + [f"T_{name}_{kind}.png" for kind in ("Color", "Normal", "ORM")]
    missing = [f for f in files if not os.path.exists(f"{SOURCE}/{f}")]
    if missing:
        unreal.log_warning(f"KAIJU skipped {name}: no {missing}")
        return
    maps = {kind: texture(f"T_{name}_{kind}.png", folder, kind) for kind in ("Color", "Normal", "ORM")}

    options = unreal.FbxImportUI()
    for key, value in dict(import_mesh=True, import_as_skeletal=True, import_animations=False, import_materials=False, import_textures=False,
                           create_physics_asset=False, automated_import_should_detect_type=False,
                           mesh_type_to_import=unreal.FBXImportType.FBXIT_SKELETAL_MESH).items():
        options.set_editor_property(key, value)
    skin = options.get_editor_property("skeletal_mesh_import_data")
    skin.set_editor_property("normal_import_method", unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS)
    skin.set_editor_property("import_morph_targets", False)
    skin.set_editor_property("update_skeleton_reference_pose", True)
    mesh = bring(f"SK_{name}.fbx", folder, options, unreal.FbxFactory())

    path = f"{folder}/MI_{name}"
    paint = assets.load_asset(path) if assets.does_asset_exist(path) else tools.create_asset(f"MI_{name}", folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    lib.set_material_instance_parent(paint, body_material())
    for kind, image in maps.items():
        lib.set_material_instance_texture_parameter_value(paint, kind, image)
    for key, value in COAT.get(name, {}).items():
        if isinstance(value, tuple):
            lib.set_material_instance_vector_parameter_value(paint, key, unreal.LinearColor(*value, 1.0))
        else:
            lib.set_material_instance_scalar_parameter_value(paint, key, value)
    # Both models are closed, and the fur has blades for either side.
    sides = paint.get_editor_property("base_property_overrides")
    sides.set_editor_property("override_two_sided", False)
    paint.set_editor_property("base_property_overrides", sides)
    lib.update_material_instance(paint)
    save(paint)

    slots = [unreal.SkeletalMaterial(material_interface=paint, material_slot_name=slot.get_editor_property("material_slot_name"))
             for slot in mesh.get_editor_property("materials")]
    mesh.set_editor_property("materials", slots)
    if any(slot.get_editor_property("material_interface") != paint for slot in mesh.get_editor_property("materials")):
        raise RuntimeError(f"{name} did not keep its material")
    save(mesh)
    save(mesh.get_editor_property("skeleton"))
    box = mesh.get_bounds()
    unreal.log(f"KAIJU {name}: {len(slots)} material, middle {box.origin}, half size {box.box_extent}")

    data = assets.load_asset(f"/Game/Monsters/DA_{name}")
    data.set_editor_property("mesh", mesh)
    save(data)


def sounds():
    made = {}
    for file in sorted(glob.glob(f"{SOURCE}/S_*.wav")):
        name = os.path.splitext(os.path.basename(file))[0]
        wave = bring(name + ".wav", "/Game/Sounds")
        # Ready the moment a foot lands.
        wave.set_editor_property("loading_behavior", unreal.SoundWaveLoadingBehavior.FORCE_INLINE)
        save(wave)
        made.setdefault(name.rstrip("_0123456789"), []).append(wave)
    if not made:
        unreal.log_warning("KAIJU skipped the sounds: none made")
        return
    for name, light in (("Golem", "S_Golem_Swing"), ("Fenrir", "S_Bite")):
        data = assets.load_asset(f"/Game/Monsters/DA_{name}")
        data.set_editor_property("step_sounds", made[f"S_{name}_Step"])
        data.set_editor_property("light_sounds", made[light])
        data.set_editor_property("heavy_sounds", made[f"S_{name}_Swing"])
        save(data)
    data = effects()
    for key, name in (("light_hit_sounds", "S_Hit_Light"), ("heavy_hit_sounds", "S_Hit_Heavy"), ("wave_sounds", "S_Wave"),
                      ("crash_sounds", "S_Crash"), ("down_sounds", "S_Land")):
        data.set_editor_property(key, made[name])
    save(data)


def effects():
    path = "/Game/Effects/DA_Effects"
    if assets.does_asset_exist(path):
        return assets.load_asset(path)
    factory = unreal.DataAssetFactory()
    factory.set_editor_property("data_asset_class", unreal.KaijuEffectsData)
    return tools.create_asset("DA_Effects", "/Game/Effects", unreal.KaijuEffectsData, factory)


def dust():
    image = texture("T_Dust.png", "/Game/Effects", "Dust")

    # Lit out of the engine's light volume, which is soft. Pixel by pixel, a strip of sun between two houses cuts every puff like a
    # knife, because it is flat, and the dust turns into slats of light.
    g = Graph("/Game/Effects/M_Dust", blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True, tangent_space_normal=False,
              translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE,
              used_with_instanced_static_meshes=True, cast_dynamic_shadow_as_masked=False)
    age, seed, thick, size, shade = (g.node("PerInstanceCustomData", data_index=i, const_default_value=v) for i, v in enumerate((0.3, 0.2, 0.6, 1.0, 0.0)))
    uv = g.node("TextureCoordinate")

    # Turns each square to face the camera. A shade above 1 means fire, and fire is taller than it is wide.
    local = g.node("PreSkinnedPosition")
    face = g.code("float2 Shape = Shade > 1.0 ? float2(0.62, 1.55) : 1.0;\n"
                  "return ((ResolvedView.ViewRight * (UV.x - 0.5) * Shape.x + ResolvedView.ViewUp * (0.5 - UV.y) * Shape.y) * 100.0 - Local) * Size;",
                  3, UV=uv, Local=local, Size=size, Shade=shade)
    g.finish(face, "", P.MP_WORLD_POSITION_OFFSET)

    # Seed picks one of the four puffs and turns it, slowly turning on.
    spin = "float A = Seed * 41.0 + (Seed - 0.5) * Age * 1.4; float S = sin(A), C = cos(A);\n"
    place = g.code(spin + "float2 P = UV - 0.5; P = clamp(float2(C * P.x - S * P.y, S * P.x + C * P.y) + 0.5, 0.004, 0.996);\n"
                   "float N = floor(frac(Seed * 7.3) * 4.0); return (P + float2(fmod(N, 2.0), floor(N / 2.0))) * 0.5;", 2, UV=uv, Seed=seed, Age=age)
    puff = g.node("TextureSample", texture=image)
    puff.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    g.join(place, "", puff, "UVs")
    normal = g.code(spin + "float2 T = Puff.xy * 2.0 - 1.0; T.y = -T.y; T = float2(C * T.x + S * T.y, -S * T.x + C * T.y); T.y = -T.y;\n"
                    "// Leaning up lets the sky and a low sun behind it light the dust, the way light passes through it.\n"
                    "return normalize(ResolvedView.ViewRight * T.x + ResolvedView.ViewUp * T.y - ResolvedView.ViewForward * 0.3 + float3(0, 0, 0.9));",
                    3, Puff=(puff, "RGB"), Seed=seed, Age=age)
    g.finish(normal, "", P.MP_NORMAL)

    color = g.node("VectorParameter", parameter_name="Color", default_value=unreal.LinearColor(0.40, 0.35, 0.29, 1))
    tint = g.code("return lerp(Color.rgb, Shade > 0 ? float3(0.035, 0.033, 0.032) : float3(0.80, 0.80, 0.79), min(1.0, abs(Shade))) * (0.55 + 0.6 * Puff.z);", 3, Color=color, Puff=(puff, "RGB"), Shade=shade)
    g.finish(tint, "", P.MP_BASE_COLOR)
    # Yellow inside and red at the edges
    fire = g.code("float Hot = smoothstep(0.35, 0.95, Alpha * Puff.z) * saturate(Shade - 1.0);\n"
                  "return lerp(float3(0.75, 0.085, 0.008), float3(1.0, 0.36, 0.06), Hot) * max(0.0, Shade - 1.0) * Fire;", 3, Shade=shade, Puff=(puff, "RGB"), Alpha=(puff, "A"),
                  Fire=g.node("ScalarParameter", parameter_name="Fire", default_value=1.0))
    g.finish(fire, "", P.MP_EMISSIVE_COLOR)
    rough = g.node("Constant", r=1.0)
    g.finish(rough, "", P.MP_ROUGHNESS)
    shine = g.node("Constant", r=0.0)
    g.finish(shine, "", P.MP_SPECULAR)

    depth = g.node("PixelDepth")
    # Thin parts go first as it spreads, and it never hangs right in front of the lens.
    see = g.code("float Worn = Age * Age * 0.75; float D = saturate((Alpha - Worn) / (1.02 - Worn));\n"
                 "return D * Thick * smoothstep(0.0, 0.05, Age) * pow(1.0 - Age, 1.2) * saturate((Depth - 600.0) / 2500.0);",
                 1, Alpha=(puff, "A"), Age=age, Thick=thick, Depth=depth)
    soft = g.node("DepthFade")
    soft.set_editor_property("fade_distance_default", 250.0)
    g.join(see, "", soft, lib.get_material_expression_input_names(soft)[0])
    g.finish(soft, "", P.MP_OPACITY)
    dust_material = g.save()

    g = Graph("/Game/Effects/M_Grit", used_with_instanced_static_meshes=True)
    # Stones of the street, or drops of the harbour
    water = g.node("PerInstanceCustomData", data_index=0, const_default_value=0.0)
    color = g.code("return lerp(float3(0.11, 0.105, 0.10), float3(0.72, 0.77, 0.79), Water);", 3, Water=water)
    g.finish(color, "", P.MP_BASE_COLOR)
    rough = g.code("return lerp(0.95, 0.2, Water);", 1, Water=water)
    g.finish(rough, "", P.MP_ROUGHNESS)
    grit_material = g.save()

    options = unreal.FbxImportUI()
    for key, value in dict(import_mesh=True, import_as_skeletal=False, import_materials=False, import_textures=False,
                           automated_import_should_detect_type=False, mesh_type_to_import=unreal.FBXImportType.FBXIT_STATIC_MESH).items():
        options.set_editor_property(key, value)
    options.get_editor_property("static_mesh_import_data").set_editor_property("auto_generate_collision", False)
    grit = bring("SM_Grit.obj", "/Game/Effects", options, unreal.FbxFactory())
    grit.set_material(0, grit_material)
    save(grit)

    data = effects()
    data.set_editor_property("dust_material", dust_material)
    data.set_editor_property("dust_mesh", unreal.load_asset("/Engine/BasicShapes/Plane"))
    data.set_editor_property("grit_mesh", grit)
    data.set_editor_property("grit_material", grit_material)
    save(data)


def spray():
    """Water in the harbour: upright plumes that play a sequence of pictures, and foam that lies on the surface. Out of a blow the
    same plumes shoot to every side, as stone dust."""
    if not os.path.exists(f"{SOURCE}/T_Spray.png"):
        unreal.log_warning("KAIJU skipped the spray: not made")
        return
    plume, lace = texture("T_Spray.png", "/Game/Effects", "Dust"), texture("T_Foam.png", "/Game/Effects", "Dust")
    for one in (plume, lace):
        # A splash is over before they would have loaded.
        one.set_editor_property("never_stream", True)
        save(one)
    g = Graph("/Game/Effects/M_Spray", blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True, tangent_space_normal=False,
              translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE, used_with_instanced_static_meshes=True)
    # What it is: 1 is foam, 0 is water, -1 is stone dust. And where it shoots to.
    age, seed, thick, wide, high, foam, ax, ay, az = (g.node("PerInstanceCustomData", data_index=i, const_default_value=v)
                                                      for i, v in enumerate((0.3, 0.2, 0.8, 10.0, 10.0, 0.0, 0.0, 0.0, 1.0)))
    uv = g.node("TextureCoordinate")
    axis = g.code("return float3(X, Y, Z);", 3, X=ax, Y=ay, Z=az)
    # Dust starts as fast as it will ever be, and never falls back: it plays the first nine pictures only.
    age = g.code("return Foam < -0.5 ? (1.0 - (1.0 - Age) * (1.0 - Age)) * 0.6 : Age;", 1, Age=(clock := age), Foam=foam)
    beside = "float3 Side = Foam < -0.5 ? normalize(cross(Axis, ResolvedView.ViewForward) + 0.0001) : normalize(float3(ResolvedView.ViewRight.xy, 0.0001));\n"

    # Plumes stand on the water and turn round to the camera. The instance is one and a half times as large as either side.
    where = g.code(beside + "float S = sin(Seed * 41.0), C = cos(Seed * 41.0); float2 P = UV - 0.5;\n"
                   "float3 Stands = Side * P.x * Wide + Axis * (1.0 - UV.y) * High; float3 Lies = float3(C * P.x - S * P.y, S * P.x + C * P.y, 0) * Wide;\n"
                   "return (Foam > 0.5 ? Lies : Stands) * 100.0 - Local * max(Wide, High) * 1.5;",
                   3, UV=uv, Local=g.node("PreSkinnedPosition"), Seed=seed, Wide=wide, High=high, Foam=foam, Axis=axis)
    g.finish(where, "", P.MP_WORLD_POSITION_OFFSET)

    def shown(step):
        """One of the sixteen pictures, mirrored for every other plume"""
        at = g.code(f"float N = min(floor(Age * 15.0) + {step}, 15.0); float2 P = float2(frac(Seed * 7.3) > 0.5 ? 1.0 - UV.x : UV.x, UV.y);\n"
                    "// A jet comes out of one spot.\n"
                    "P.x = Foam < -0.5 ? 0.5 + (P.x - 0.5) / lerp(0.35, 1.0, 1.0 - UV.y) : P.x; P = clamp(P, 0.004, 0.996);\n"
                    "return (P + float2(fmod(N, 4.0), floor(N / 4.0))) * 0.25;", 2, UV=uv, Seed=seed, Age=age, Foam=foam)
        one = g.node("TextureSample", texture=plume)
        one.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
        g.join(at, "", one, "UVs")
        return one

    def threads(metres, shift):
        one = g.node("TextureSample", texture=lace)
        one.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
        g.join(g.code(f"return UV * Wide / {metres} + Seed * {shift};", 2, UV=uv, Wide=wide, Seed=seed), "", one, "UVs")
        return one

    a, b, fine, coarse = shown("0.0"), shown("1.0"), threads(9.0, 3.7), threads(21.0, 11.3)
    see = g.code("if (Foam > 0.5) {\n"
                 "  float R = length(UV - 0.5) * 2.0 + (0.5 - Coarse.x) * 0.22, Reach = lerp(0.35, 0.95, 1.0 - pow(1.0 - Age, 3.0));\n"
                 "  // Most of it where the wave runs, then only threads, then nothing.\n"
                 "  float Lace = Fine.x * 0.6 + Coarse.x * 0.6 + smoothstep(Reach * 0.4, Reach * 0.8, R) * 0.32 * (1.0 - Age);\n"
                 "  return smoothstep(Reach, Reach * 0.7, R) * saturate((Lace - lerp(0.42, 1.1, Age)) * 2.4) * Thick * saturate(Age * 12.0);\n"
                 "}\n"
                 "float Fades = Foam < -0.5 ? pow(1.0 - Clock, 1.3) * smoothstep(0.0, 0.07, 1.0 - UV.y) : saturate((1.0 - Age) * 8.0);\n"
                 "return pow(saturate(lerp(A, B, frac(Age * 15.0))), 1.35) * Thick * Fades * saturate((Depth - 600.0) / 2500.0);",
                 1, UV=uv, Age=age, Clock=clock, Thick=thick, Foam=foam, A=(a, "A"), B=(b, "A"), Fine=(fine, "RGB"), Coarse=(coarse, "RGB"), Depth=g.node("PixelDepth"))
    soft = g.node("DepthFade")
    g.join(see, "", soft, lib.get_material_expression_input_names(soft)[0])
    g.join(g.code("return Foam > 0.5 ? 0.5 : 180.0;", 1, Foam=foam), "", soft, lib.get_material_expression_input_names(soft)[1])
    g.finish(soft, "", P.MP_OPACITY)

    normal = g.code(beside + "float2 T = lerp(A.xy, B.xy, frac(Age * 15.0)) * 2.0 - 1.0; T.x *= frac(Seed * 7.3) > 0.5 ? -1.0 : 1.0;\n"
                    "return Foam > 0.5 ? float3(0, 0, 1) : normalize(Side * T.x - Axis * T.y + float3(0, 0, 0.9) - ResolvedView.ViewForward * 0.35);",
                    3, A=(a, "RGB"), B=(b, "RGB"), Age=age, Seed=seed, Foam=foam, Axis=axis)
    g.finish(normal, "", P.MP_NORMAL)
    color = g.code("return Foam > 0.5 ? float3(0.62, 0.66, 0.66) : (Foam < -0.5 ? float3(0.33, 0.29, 0.24) : float3(0.84, 0.88, 0.90)) * (0.45 + 0.6 * lerp(A.z, B.z, frac(Age * 15.0)));",
                   3, A=(a, "RGB"), B=(b, "RGB"), Age=age, Foam=foam)
    g.finish(color, "", P.MP_BASE_COLOR)
    g.finish(g.node("Constant", r=0.8), "", P.MP_ROUGHNESS)
    g.finish(g.node("Constant", r=0.1), "", P.MP_SPECULAR)
    data = effects()
    data.set_editor_property("spray_material", g.save())
    save(data)


def fire():
    """Flames that stand upright, turn round to the camera and play a sequence of pictures. The thicker, the hotter."""
    if not os.path.exists(f"{SOURCE}/T_Fire.png"):
        unreal.log_warning("KAIJU skipped the fire: not made")
        return
    image = texture("T_Fire.png", "/Game/Effects", "Dust")
    # It is seen the moment a wall breaks.
    image.set_editor_property("never_stream", True)
    save(image)
    # Without the largest offset a flame would go out as soon as its foot is outside of the picture.
    g = Graph("/Game/Effects/M_Fire", blend_mode=unreal.BlendMode.BLEND_ALPHA_COMPOSITE, shading_model=unreal.MaterialShadingModel.MSM_UNLIT,
              two_sided=True, used_with_instanced_static_meshes=True, max_world_position_offset_displacement=1600.0)
    seed, wide, high = (g.node("PerInstanceCustomData", data_index=i, const_default_value=v) for i, v in enumerate((0.2, 6.0, 9.0)))
    uv, burns = g.node("TextureCoordinate"), g.node("ScalarParameter", parameter_name="Burns", default_value=1.0)
    lean = g.node("VectorParameter", parameter_name="Lean", default_value=unreal.LinearColor(0, 0, 0, 0))

    # The wind takes the tips more than the foot. The instance is as large as its longer side.
    where = g.code("float Up = 1.0 - UV.y; float3 Side = normalize(float3(ResolvedView.ViewRight.xy, 0.0001));\n"
                   "return (Side * (UV.x - 0.5) * Wide + (float3(0, 0, 1) + Lean.xyz * Up) * Up * High) * 100.0 - Local * max(Wide, High);",
                   3, UV=uv, Local=g.node("PreSkinnedPosition"), Wide=wide, High=high, Lean=(lean, "RGB"))
    g.finish(where, "", P.MP_WORLD_POSITION_OFFSET)

    # Every flame is somewhere else in the sequence, burns a little faster or slower, and every other one is mirrored.
    beat = g.code("return Time * lerp(26.0, 34.0, frac(Seed * 3.7)) + Seed * 64.0;", 1, Time=g.node("Time"), Seed=seed)

    def shown(step):
        at = g.code(f"float N = fmod(floor(Beat) + {step}, 64.0); float2 P = clamp(float2(frac(Seed * 7.3) > 0.5 ? 1.0 - UV.x : UV.x, UV.y), 0.004, 0.996);\n"
                    "return (P + float2(fmod(N, 8.0), floor(N / 8.0))) * 0.125;", 2, UV=uv, Seed=seed, Beat=beat)
        one = g.node("TextureSample", texture=image)
        one.set_editor_property("sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
        g.join(at, "", one, "UVs")
        return one, "R"

    thick = g.code("return max(0.0, lerp(A, B, frac(Beat)) * 1.8 - (1.0 - Burns)) * Burns;", 1, A=shown("0.0"), B=shown("1.0"), Beat=beat, Burns=burns)
    soft = g.node("DepthFade", opacity_default=1.0, fade_distance_default=120.0)
    seen = g.code("return Soft * saturate((Depth - 600.0) / 2500.0);", 1, Soft=soft, Depth=g.node("PixelDepth"))
    # Thin flames are red, thick ones yellow, and the film makes the thickest white.
    g.finish(g.code("return Thick * lerp(float3(1.0, 0.08, 0.005), float3(1.0, 0.38, 0.06), saturate(Thick * 0.7)) * Glow * Seen;", 3, Thick=thick, Seen=seen,
                    Glow=g.node("ScalarParameter", parameter_name="Glow", default_value=2.2)), "", P.MP_EMISSIVE_COLOR)
    g.finish(g.code("return (1.0 - exp(-1.6 * Thick)) * 0.9 * Seen;", 1, Thick=thick, Seen=seen), "", P.MP_OPACITY)
    g.save()


def cracks():
    """Broken asphalt, laid on the street from above: craters, and the footprints of giants."""
    kinds = sorted(os.path.basename(f)[:-len("_Color.png")] for what in ("Crack", "Step") for f in glob.glob(f"{SOURCE}/T_{what}_*_Color.png"))
    if not kinds:
        unreal.log_warning("KAIJU skipped the cracks: none painted")
        return
    looks = []
    for kind in kinds:
        maps = {}
        for name in ("Color", "Normal", "ORM"):
            maps[name] = texture(f"{kind}_{name}.png", "/Game/Effects", name)
            # Nothing else would load it in time: a blow shows it from one frame to the next.
            maps[name].set_editor_property("never_stream", True)
            save(maps[name])
        looks.append(maps)

    g = Graph("/Game/Effects/M_Cracks", blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, material_domain=unreal.MaterialDomain.MD_DEFERRED_DECAL)
    samples = {}
    for name, sampler in (("Color", "SAMPLERTYPE_COLOR"), ("Normal", "SAMPLERTYPE_NORMAL"), ("ORM", "SAMPLERTYPE_MASKS")):
        samples[name] = g.node("TextureSampleParameter2D", parameter_name=name, texture=looks[0][name])
        samples[name].set_editor_property("sampler_type", getattr(unreal.MaterialSamplerType, sampler))
    # It runs outwards while the blow lands.
    hides = g.code("return Hides * Strength * saturate((Grown * 1.3 - length(UV - 0.5) * 2.0) / 0.3);", 1, UV=g.node("TextureCoordinate"), Hides=(samples["Color"], "A"),
                   Strength=g.node("ScalarParameter", parameter_name="Strength", default_value=1.0), Grown=g.node("ScalarParameter", parameter_name="Grown", default_value=1.0))
    g.finish(hides, "", P.MP_OPACITY)
    g.finish(samples["Color"], "RGB", P.MP_BASE_COLOR)
    g.finish(samples["Normal"], "RGB", P.MP_NORMAL)
    g.finish(samples["ORM"], "G", P.MP_ROUGHNESS)
    parent = g.save()

    # What stands up in a crater: on top it is the street, and where it broke one sees what the street lies on.
    broken = {name: texture(f"T_Slab_{name}.png", "/Game/Effects", name) for name in ("Color", "Normal")}
    g = Graph("/Game/Effects/M_Slab")
    for name, sampler, into in (("Color", "SAMPLERTYPE_COLOR", P.MP_BASE_COLOR), ("Normal", "SAMPLERTYPE_NORMAL", P.MP_NORMAL)):
        broken[name].set_editor_property("never_stream", True)
        # No seam where the picture begins again
        broken[name].set_editor_property("address_x", unreal.TextureAddress.TA_MIRROR)
        save(broken[name])
        one = g.node("TextureSample", texture=broken[name])
        one.set_editor_property("sampler_type", getattr(unreal.MaterialSamplerType, sampler))
        g.finish(one, "RGB", into)
    g.finish(g.node("Constant", r=0.95), "", P.MP_ROUGHNESS)
    slab = g.save()
    options = unreal.FbxImportUI()
    for key, value in dict(import_mesh=True, import_as_skeletal=False, import_materials=False, import_textures=False,
                           automated_import_should_detect_type=False, mesh_type_to_import=unreal.FBXImportType.FBXIT_STATIC_MESH).items():
        options.set_editor_property(key, value)
    for key, value in dict(auto_generate_collision=False, generate_lightmap_u_vs=False, build_nanite=False, combine_meshes=True,
                           normal_import_method=unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS).items():
        options.get_editor_property("static_mesh_import_data").set_editor_property(key, value)
    for kind in kinds:
        if kind.startswith("T_Crack"):
            mesh = bring(f"SM_{kind[2:]}.obj", "/Game/Effects", options, unreal.FbxFactory())
            slots = [str(slot.get_editor_property("imported_material_slot_name")) for slot in mesh.get_editor_property("static_materials")]
            unreal.log(f"KAIJU {mesh.get_name()} {slots} {mesh.get_bounding_box()}")
            unreal.KaijuContentTools.set_materials(mesh, [unreal.load_asset("/Game/City/Materials/MI_Ground_Asphalt") if "Top" in slot else slab for slot in slots])
            save(mesh)

    made = {"Crack": [], "Step": []}
    for kind, maps in zip(kinds, looks):
        name = "MI_" + kind[2:]
        path = f"/Game/Effects/{name}"
        one = assets.load_asset(path) if assets.does_asset_exist(path) else tools.create_asset(name, "/Game/Effects", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        lib.set_material_instance_parent(one, parent)
        for key, image in maps.items():
            lib.set_material_instance_texture_parameter_value(one, key, image)
        lib.update_material_instance(one)
        made[kind.split("_")[1]].append(save(one))
    data = effects()
    data.set_editor_property("cracks", made["Crack"])
    data.set_editor_property("footprints", made["Step"])
    save(data)


for part in PARTS:
    {"Golem": lambda: monster("Golem"), "Fenrir": lambda: monster("Fenrir"), "Sounds": sounds, "Dust": dust, "Spray": spray, "Fire": fire, "Cracks": cracks}[part]()
unreal.log("KAIJU art ready")
