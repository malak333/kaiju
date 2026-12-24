#include "Monster/MonsterData.h"
#include "Rules/MonsterRoster.h"

void UMonsterData::FillStartingNumbers(EMonsterKind Kind)
{
	const bool bGolem = Kind == EMonsterKind::Golem;
	Gravity = 2.5f;
	if (bGolem)
	{
		DisplayName = INVTEXT("Golem");
		Height = 50.f;
		Radius = 9.f;
		Mass = 3.f;
		Health = 4800.f;
		StepHeight = 6.f;
		Move = KaijuRoster::GolemMove();
		Fight = KaijuRoster::GolemFight();
		Color = FLinearColor(0.30f, 0.28f, 0.25f);
		// Broad shoulders, small head, huge forearms, short legs.
		Boxes = {
			{ FVector(0, -6, 7), FVector(8, 8, 14) }, { FVector(0, 6, 7), FVector(8, 8, 14) },
			{ FVector(0, 0, 28), FVector(14, 24, 28) }, { FVector(3, 0, 46), FVector(8, 8, 8) },
			{ FVector(4, -16, 24), FVector(9, 8, 30) }, { FVector(4, 16, 24), FVector(9, 8, 30) }
		};
		Camera = FMonsterCameraStats();
	}
	else
	{
		DisplayName = INVTEXT("Fenrir");
		Height = 30.f;
		Radius = 7.f;
		Mass = 1.f;
		Health = 3200.f;
		StepHeight = 4.f;
		Move = KaijuRoster::FenrirMove();
		Fight = KaijuRoster::FenrirFight();
		Color = FLinearColor(0.06f, 0.07f, 0.09f);
		// Lean and long, 30 m at the shoulder, head carried forward.
		Boxes = {
			{ FVector(12, -4, 8), FVector(4, 4, 16) }, { FVector(12, 4, 8), FVector(4, 4, 16) },
			{ FVector(-12, -4, 8), FVector(4, 4, 16) }, { FVector(-12, 4, 8), FVector(4, 4, 16) },
			{ FVector(0, 0, 22), FVector(34, 11, 14) }, { FVector(12, 0, 25), FVector(10, 13, 10) },
			{ FVector(23, 0, 29), FVector(10, 8, 9) }, { FVector(31, 0, 27), FVector(8, 4, 4) },
			{ FVector(-23, 0, 22), FVector(14, 3, 3) }
		};
		Camera = FMonsterCameraStats();
		Camera.KneeHeight = 7.5f;
		Camera.Distance = 60.f;
		Camera.RestPitch = 6.f;
		Camera.LagRate = 6.f;
		Camera.LagRateUp = 4.f;
		Camera.LagMax = 14.f;
		Camera.Widen = 14.f;
		Camera.FullSpeed = 62.f;
	}
}

UMonsterData* UMonsterData::MakeStarting(EMonsterKind Kind)
{
	UMonsterData* Data = NewObject<UMonsterData>();
	Data->FillStartingNumbers(Kind);
	return Data;
}
