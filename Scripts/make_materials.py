"""Creates M_Building, the gray-box building material the camera can see through. Run again to rebuild it.

Needs a renderer: run it with -AllowCommandletRendering and without -nullrhi.

Custom primitive data 0 is how far a building has faded: 0 is solid, 1 is gone. It keeps its full shadow either way.
"""
import unreal

lib = unreal.MaterialEditingLibrary
assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
PATH = "/Game/Materials/M_Building"

if assets.does_asset_exist(PATH):
    material = assets.load_asset(PATH)
    lib.delete_all_material_expressions(material)
else:
    material = unreal.AssetToolsHelpers.get_asset_tools().create_asset("M_Building", "/Game/Materials", unreal.Material, unreal.MaterialFactoryNew())
material.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)


def node(cls, x, y):
    return lib.create_material_expression(material, cls, x, y)


def join(a, out, b, into):
    if not lib.connect_material_expressions(a, out, b, into):
        raise RuntimeError(f"could not connect {a.get_name()}.{out} to {b.get_name()}.{into}; inputs are {lib.get_material_expression_input_names(b)}")


def finish(a, out, prop):
    if not lib.connect_material_property(a, out, prop):
        raise RuntimeError(f"could not connect {a.get_name()} to {prop}")


color = node(unreal.MaterialExpressionVectorParameter, -500, -300)
color.set_editor_property("parameter_name", "Color")
color.set_editor_property("default_value", unreal.LinearColor(0.32, 0.31, 0.29, 1))
finish(color, "", unreal.MaterialProperty.MP_BASE_COLOR)

rough = node(unreal.MaterialExpressionConstant, -500, -100)
rough.set_editor_property("r", 0.85)
finish(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

fade = node(unreal.MaterialExpressionScalarParameter, -1000, 100)
fade.set_editor_property("parameter_name", "Fade")
fade.set_editor_property("use_custom_primitive_data", True)
fade.set_editor_property("primitive_data_index", 0)
seen = node(unreal.MaterialExpressionOneMinus, -800, 100)
join(fade, "", seen, "")

dither = node(unreal.MaterialExpressionMaterialFunctionCall, -600, 100)
function = unreal.load_asset("/Engine/Functions/Engine_MaterialFunctions02/Utility/DitherTemporalAA")
if function is None or not dither.set_material_function(function):
    raise RuntimeError("DitherTemporalAA is missing")
join(seen, "", dither, lib.get_material_expression_input_names(dither)[0])

shadow = node(unreal.MaterialExpressionShadowReplace, -300, 100)
solid = node(unreal.MaterialExpressionConstant, -500, 250)
solid.set_editor_property("r", 1.0)
join(dither, "", shadow, "Default")
join(solid, "", shadow, "Shadow")
finish(shadow, "", unreal.MaterialProperty.MP_OPACITY_MASK)

lib.recompile_material(material)
if not assets.save_loaded_asset(material, False):
    raise RuntimeError("could not save " + PATH)
unreal.log("KAIJU wrote " + PATH)
