#include "Player/KaijuControls.h"
#include "Monster/MonsterData.h"

const FKaijuKeys& KaijuControls::KeysOf(EKaijuControl Control)
{
	static const FKaijuKeys Keys[(int32)EKaijuControl::Count] =
	{
		{ EKeys::LeftMouseButton, FKey(), EKeys::Gamepad_FaceButton_Left, { TEXT("LMB"), TEXT("X"), TEXT("Square") } },
		{ EKeys::RightMouseButton, FKey(), EKeys::Gamepad_FaceButton_Top, { TEXT("RMB"), TEXT("Y"), TEXT("Triangle") } },
		{ EKeys::LeftControl, EKeys::C, EKeys::Gamepad_FaceButton_Right, { TEXT("Ctrl"), TEXT("B"), TEXT("Circle") } },
		{ EKeys::E, FKey(), EKeys::Gamepad_LeftShoulder, { TEXT("E"), TEXT("LB"), TEXT("L1") } },
		{ EKeys::SpaceBar, FKey(), EKeys::Gamepad_FaceButton_Bottom, { TEXT("Space"), TEXT("A"), TEXT("Cross") } },
		{ EKeys::F, FKey(), EKeys::Gamepad_RightShoulder, { TEXT("F"), TEXT("RB"), TEXT("R1") } },
		{ EKeys::Q, FKey(), EKeys::Gamepad_LeftTrigger, { TEXT("Q"), TEXT("LT"), TEXT("L2") } },
		{ EKeys::W, FKey(), EKeys::Gamepad_Left2D, { TEXT("WASD"), TEXT("L"), TEXT("L") } },
		{ EKeys::Mouse2D, FKey(), EKeys::Gamepad_Right2D, { TEXT("Mouse"), TEXT("R"), TEXT("R") } },
		{ EKeys::LeftShift, FKey(), EKeys::Gamepad_RightTrigger, { TEXT("Shift"), TEXT("RT"), TEXT("R2") } },
		{ EKeys::MiddleMouseButton, EKeys::T, EKeys::Gamepad_RightThumbstick, { TEXT("T"), TEXT("R3"), TEXT("R3") } },
		{ EKeys::Escape, EKeys::P, EKeys::Gamepad_Special_Right, { TEXT("Esc"), TEXT("Menu"), TEXT("Options") } },
		{ EKeys::Enter, EKeys::SpaceBar, EKeys::Gamepad_FaceButton_Bottom, { TEXT("Enter"), TEXT("A"), TEXT("Cross") } },
		{ EKeys::Escape, EKeys::BackSpace, EKeys::Gamepad_FaceButton_Right, { TEXT("Esc"), TEXT("B"), TEXT("Circle") } }
	};
	return Keys[(int32)Control];
}

const FKaijuMoveText& KaijuControls::TextOf(EMonsterKind Kind, EMonsterMove Move)
{
	static const FKaijuMoveText Golem[7] =
	{
		{ TEXT("Stone jabs"), TEXT("Two slow punches. The second one shoves.") },
		{ TEXT("Wrecking arm"), TEXT("A wide swing that launches. Hold to put more into it.") },
		{ TEXT("Brace"), TEXT("Hold: nothing from the front can throw him, but he can't move.") },
		{ TEXT("Hurl"), TEXT("Lifts a rival and throws her the way you steer.") },
		{ TEXT("Avalanche"), TEXT("Curls up and rolls through anything weak. Hard to steer.") },
		{ TEXT("Rebuild"), TEXT("Eats a pile of rubble to heal. Any hit interrupts it.") },
		{ TEXT("Landslide"), TEXT("Damaged buildings around him fall away from him.") }
	};
	static const FKaijuMoveText Fenrir[7] =
	{
		{ TEXT("Snapping bites"), TEXT("Three quick bites, even on the run.") },
		{ TEXT("Shoulder check"), TEXT("Rams with her whole body. Launches from second gear up.") },
		{ TEXT("Sidestep"), TEXT("A quick hop out of the way that keeps her gear.") },
		{ TEXT("Drag"), TEXT("Bites on and pulls the rival along.") },
		{ TEXT("Wall kick"), TEXT("Turns on a wall without losing speed.") },
		{ TEXT("Pounce"), TEXT("A long leap that hits harder with every gear. Don't miss.") },
		{ TEXT("Unchained"), TEXT("Six seconds in third gear, whatever is in the way.") }
	};
	return (Kind == EMonsterKind::Golem ? Golem : Fenrir)[(int32)Move];
}

const TCHAR* KaijuControls::AdviceOf(int32 Which)
{
	static const TCHAR* Lines[] =
	{
		TEXT("A blow brings a damaged building down away from you. Stand on the right side of it."),
		TEXT("Golem heals at a pile of rubble. Any hit interrupts him."),
		TEXT("Fenrir gains gears on long, straight runs. Rubble and sharp turns cost her speed."),
		TEXT("The longer Golem holds back his wrecking arm, the farther it sends whoever it hits."),
		TEXT("Until 3:33 whoever falls gets up again. After that, nobody does."),
		TEXT("Avalanche rolls through anything weak. A tower stops it.")
	};
	return Lines[Which % UE_ARRAY_COUNT(Lines)];
}

const TCHAR* KaijuControls::RoleOf(EMonsterKind Kind)
{
	return Kind == EMonsterKind::Golem ? TEXT("Fifty metres of stone. Slow, and very hard to move.") : TEXT("Thirty metres at the shoulder. Speed is her weight.");
}
