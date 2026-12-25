using UnrealBuildTool;

public class Kaiju : ModuleRules
{
	public Kaiju(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		// Each file keeps its private names to itself.
		bUseUnity = false;
		PublicIncludePaths.Add(ModuleDirectory);
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "InputCore", "EnhancedInput", "PhysicsCore", "Chaos", "GeometryCollectionEngine", "Slate", "SlateCore", "ApplicationCore", "RenderCore", "AssetRegistry" });

		// Only for a test command that records what the game sounds like.
		PrivateDependencyModuleNames.Add("AudioMixer");

		// Only for a test command. The controllers themselves are read by the GameInput plugin.
		if (Target.Platform == UnrealTargetPlatform.Win64)
		{
			PrivateDependencyModuleNames.Add("GameInputBase");
		}
		else
		{
			PrivateDefinitions.Add("GAME_INPUT_SUPPORT=0");
		}
	}
}
