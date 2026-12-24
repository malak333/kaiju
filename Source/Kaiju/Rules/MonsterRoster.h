#pragma once

#include "Rules/FightRules.h"
#include "Rules/MoveRules.h"

/** The build plan's starting numbers. The data assets begin as copies of these, and the tests hold the plan's table to them. */
namespace KaijuRoster
{
	KAIJU_API FMonsterMoveStats GolemMove();
	KAIJU_API FMonsterMoveStats FenrirMove();
	KAIJU_API FMonsterFightStats GolemFight();
	KAIJU_API FMonsterFightStats FenrirFight();
}
