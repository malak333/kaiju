#pragma once

#include "Body/PoseRules.h"
#include "Rules/FightRules.h"
#include "Rules/MoveRules.h"

/** The build plan's starting numbers. The data assets begin as copies of these, and the tests hold the plan's table to them. */
namespace KaijuRoster
{
	KAIJU_API FMonsterMoveStats GolemMove();
	KAIJU_API FMonsterMoveStats FenrirMove();
	KAIJU_API FMonsterFightStats GolemFight();
	KAIJU_API FMonsterFightStats FenrirFight();
	KAIJU_API FMonsterBodyStats GolemBody();
	KAIJU_API FMonsterBodyStats FenrirBody();
	/** Where the stand-in models have their joints. Scripts/art builds them to the same numbers. */
	KAIJU_API FMonsterRig GolemRig();
	KAIJU_API FMonsterRig FenrirRig();
}
