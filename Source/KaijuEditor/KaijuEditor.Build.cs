using UnrealBuildTool;

/** Tools for the content scripts. Never part of the game itself. */
public class KaijuEditor : ModuleRules
{
	public KaijuEditor(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine" });
		PrivateDependencyModuleNames.AddRange(new string[] { "UnrealEd", "AssetRegistry", "Chaos", "GeometryCollectionEngine", "PlanarCut", "FractureEngine", "DataflowCore", "MeshDescription", "StaticMeshDescription", "MeshReductionInterface", "RawMesh" });
	}
}
