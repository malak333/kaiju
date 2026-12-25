"""Creates M_Glow, the plain burning colour of an enraged monster's eyes. Run again to rebuild it.

Needs a renderer: run it with -AllowCommandletRendering and without -nullrhi, as run_py.sh does.
"""
import unreal

lib = unreal.MaterialEditingLibrary
assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
PATH = "/Game/Effects/M_Glow"

if assets.does_asset_exist(PATH):
    material = assets.load_asset(PATH)
    lib.delete_all_material_expressions(material)
else:
    material = unreal.AssetToolsHelpers.get_asset_tools().create_asset("M_Glow", "/Game/Effects", unreal.Material, unreal.MaterialFactoryNew())
material.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)

colour = lib.create_material_expression(material, unreal.MaterialExpressionVectorParameter, -600, 0)
colour.set_editor_property("parameter_name", "Colour")
colour.set_editor_property("default_value", unreal.LinearColor(1.0, 0.3, 0.05, 1))
strength = lib.create_material_expression(material, unreal.MaterialExpressionScalarParameter, -600, 200)
strength.set_editor_property("parameter_name", "Strength")
strength.set_editor_property("default_value", 20.0)
times = lib.create_material_expression(material, unreal.MaterialExpressionMultiply, -300, 0)
if not (lib.connect_material_expressions(colour, "", times, "A") and lib.connect_material_expressions(strength, "", times, "B")
        and lib.connect_material_property(times, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)):
    raise RuntimeError("could not connect M_Glow")

lib.recompile_material(material)
if not assets.save_loaded_asset(material, False):
    raise RuntimeError("could not save " + PATH)
unreal.log("KAIJU wrote " + PATH)
unreal.log("KAIJU glow ready")
