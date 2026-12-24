using UnrealBuildTool;

public class KaijuEditorTarget : TargetRules
{
	public KaijuEditorTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Editor;
		DefaultBuildSettings = BuildSettingsVersion.V8;
		IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_9;
		ExtraModuleNames.AddRange(new string[] { "Kaiju", "KaijuEditor" });
	}
}
