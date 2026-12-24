"""Shared by the scripts that bring art into Unreal: importing, saving, and building materials."""
import os
import unreal

GENERATED = os.path.join(unreal.SystemLibrary.get_project_directory(), "Art", "Generated").replace("\\", "/")
SOURCE = os.environ.get("KAIJU_ART_FROM") or GENERATED
lib = unreal.MaterialEditingLibrary
assets = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
tools = unreal.AssetToolsHelpers.get_asset_tools()
P = unreal.MaterialProperty


def bring(file, folder, options=None, factory=None):
    task = unreal.AssetImportTask()
    for name, value in dict(filename=f"{SOURCE}/{file}", destination_path=folder, automated=True, replace_existing=True, save=False).items():
        task.set_editor_property(name, value)
    if options:
        task.set_editor_property("options", options)
    if factory:
        task.set_editor_property("factory", factory)
    tools.import_asset_tasks([task])
    asset = assets.load_asset(f"{folder}/{os.path.splitext(file)[0]}")
    if asset is None:
        raise RuntimeError(f"could not import {file}: {task.get_editor_property('imported_object_paths')}")
    return asset


def save(asset):
    if not assets.save_loaded_asset(asset, False):
        raise RuntimeError(f"could not save {asset.get_name()}")
    unreal.log(f"KAIJU wrote {asset.get_path_name()}")
    return asset


def texture(file, folder, kind):
    asset = bring(file, folder)
    asset.set_editor_property("srgb", kind == "Color")
    asset.set_editor_property("compression_settings", {
        "Color": unreal.TextureCompressionSettings.TC_DEFAULT, "Normal": unreal.TextureCompressionSettings.TC_NORMALMAP,
        "ORM": unreal.TextureCompressionSettings.TC_MASKS, "Dust": unreal.TextureCompressionSettings.TC_BC7}[kind])
    if kind == "Normal":
        asset.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP)
    return save(asset)


class Graph:
    """A material built from scratch each time."""

    def __init__(self, path, **settings):
        folder, name = path.rsplit("/", 1)
        if assets.does_asset_exist(path):
            self.material = assets.load_asset(path)
            lib.delete_all_material_expressions(self.material)
        else:
            self.material = tools.create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
        for key, value in settings.items():
            self.material.set_editor_property(key, value)
        self.row = 0

    def node(self, kind, **settings):
        self.row += 1
        made = lib.create_material_expression(self.material, getattr(unreal, "MaterialExpression" + kind), -300 - 250 * (self.row % 4), 90 * self.row)
        for key, value in settings.items():
            made.set_editor_property(key, value)
        return made

    def join(self, a, out, b, into):
        if not lib.connect_material_expressions(a, out, b, into):
            raise RuntimeError(f"could not connect {a.get_name()}.{out} to {b.get_name()}.{into}; inputs are {lib.get_material_expression_input_names(b)}")

    def code(self, text, width, **inputs):
        """A few lines of shader code with named inputs, each a node or a (node, output) pair."""
        size = {1: "CMOT_FLOAT1", 2: "CMOT_FLOAT2", 3: "CMOT_FLOAT3", 4: "CMOT_FLOAT4"}[width]
        slots = []
        for name in inputs:
            slot = unreal.CustomInput()
            slot.set_editor_property("input_name", name)
            slots.append(slot)
        made = self.node("Custom", code=text, output_type=getattr(unreal.CustomMaterialOutputType, size), inputs=slots)
        for name, source in inputs.items():
            node, out = source if isinstance(source, tuple) else (source, "")
            self.join(node, out, made, name)
        return made

    def finish(self, node, out, prop):
        if not lib.connect_material_property(node, out, prop):
            raise RuntimeError(f"could not connect {node.get_name()} to {prop}")

    def save(self):
        lib.recompile_material(self.material)
        return save(self.material)
