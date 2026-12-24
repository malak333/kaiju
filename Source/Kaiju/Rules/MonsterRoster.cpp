#include "Rules/MonsterRoster.h"

namespace KaijuRoster
{
	FMonsterMoveStats GolemMove()
	{
		FMonsterMoveStats Stats;
		Stats.GearSpeeds = { 25.f };
		Stats.WalkSpeed = 13.f;
		Stats.TimeToTop = 2.5f;
		Stats.TimeToStop = 1.5f;
		Stats.TurnRateAtTop = 60.f;
		Stats.TurnRateStanding = 90.f;
		Stats.TurnEase = 0.22f;
		Stats.Grip = 5.f;
		return Stats;
	}

	FMonsterMoveStats FenrirMove()
	{
		FMonsterMoveStats Stats;
		Stats.GearSpeeds = { 22.f, 35.f, 50.f, 62.f };
		Stats.WalkSpeed = 16.f;
		Stats.TimeToTop = 1.5f;
		Stats.TimeToStop = 0.8f;
		Stats.TurnRateAtTop = 120.f;
		Stats.TurnRateStanding = 260.f;
		Stats.TurnEase = 0.08f;
		Stats.Grip = 6.f;
		Stats.GearFillTimes = { 0.35f, 0.6f, 0.9f };
		return Stats;
	}
}
