#pragma once

#include "InputCoreTypes.h"
#include "Rules/FightRules.h"

enum class EMonsterKind : uint8;

/** What a player holds, for the names and shapes of its buttons. */
enum class EKaijuDevice : uint8 { Keyboard, Xbox, PlayStation };

/** Everything a player can do. The first seven are the seven moves. */
enum class EKaijuControl : uint8
{
	Light, Heavy, Guard, Grab, Travel, Signature, Ultimate,
	Move, Look, Sprint, LockOn, Pause, Accept, Back, Count
};

/** One row of the table of keys. The controls, the pictures of the buttons and the help all read it. */
struct FKaijuKeys
{
	FKey Keyboard;
	/** Does the same */
	FKey Keyboard2;
	FKey Pad;
	/** How it is written on a keyboard or mouse, on an Xbox controller, and on a PlayStation one */
	const TCHAR* Names[3];
};

struct FKaijuMoveText
{
	const TCHAR* Name;
	const TCHAR* Line;
};

namespace KaijuControls
{
	const FKaijuKeys& KeysOf(EKaijuControl Control);
	inline const TCHAR* NameOf(EKaijuControl Control, EKaijuDevice Device) { return KeysOf(Control).Names[(int32)Device]; }

	/** What a move is called and does, in one line. */
	const FKaijuMoveText& TextOf(EMonsterKind Kind, EMonsterMove Move);
	/** What the monster is, in a few words. */
	const TCHAR* RoleOf(EMonsterKind Kind);
	/** Something worth knowing, to read while a level loads. Any number will do. */
	const TCHAR* AdviceOf(int32 Which);
}
