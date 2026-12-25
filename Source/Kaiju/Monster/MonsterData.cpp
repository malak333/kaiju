#include "Monster/MonsterData.h"
#include "Rules/MonsterRoster.h"

void UMonsterData::FillStartingNumbers(EMonsterKind Kind)
{
	const bool bGolem = Kind == EMonsterKind::Golem;
	RigKind = Kind;
	Gravity = 2.5f;
	if (bGolem)
	{
		DisplayName = INVTEXT("Golem");
		Height = 50.f;
		Radius = 9.f;
		Front = 0.f;
		Back = 0.f;
		Mass = 3.f;
		Health = 4800.f;
		StepHeight = 6.f;
		Move = KaijuRoster::GolemMove();
		Fight = KaijuRoster::GolemFight();
		Body = KaijuRoster::GolemBody();
		StepDust = FDustBurst();
		StepDust.Puffs = 14;
		StepDust.Size = 6.f;
		StepDust.Growth = 3.f;
		StepDust.Radius = 5.f;
		StepDust.Speed = 20.f;
		StepDust.Rise = 3.f;
		StepDust.Life = 2.4f;
		StepDust.Thickness = 0.8f;
		StepDust.Pieces = 12;
		StepShake = 0.55f;
		StepVolume = 1.f;
		Camera = FMonsterCameraStats();
		// He is so wide that a rival has to stand further to the side to be seen past him.
		Camera.LockOn.Aside = 23.f;
	}
	else
	{
		DisplayName = INVTEXT("Fenrir");
		Height = 30.f;
		Radius = 7.f;
		Front = 27.f;
		Back = 12.f;
		Mass = 1.f;
		Health = 3200.f;
		StepHeight = 4.f;
		Move = KaijuRoster::FenrirMove();
		Fight = KaijuRoster::FenrirFight();
		Body = KaijuRoster::FenrirBody();
		StepDust = FDustBurst();
		StepDust.Puffs = 6;
		StepDust.Size = 3.6f;
		StepDust.Growth = 3.f;
		StepDust.Radius = 1.8f;
		StepDust.Speed = 9.f;
		StepDust.Rise = 3.f;
		StepDust.Life = 1.3f;
		StepDust.Thickness = 0.75f;
		StepDust.Pieces = 4;
		StepDust.PieceSize = 0.35f;
		StepDust.PieceSpeed = 12.f;
		StepShake = 0.22f;
		StepVolume = 0.6f;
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

FMonsterRig UMonsterData::MakeRig() const
{
	return RigKind == EMonsterKind::Golem ? KaijuRoster::GolemRig() : KaijuRoster::FenrirRig();
}

UMonsterData* UMonsterData::MakeStarting(EMonsterKind Kind)
{
	UMonsterData* Data = NewObject<UMonsterData>();
	Data->FillStartingNumbers(Kind);
	return Data;
}
