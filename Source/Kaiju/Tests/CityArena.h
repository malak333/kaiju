#pragma once

#include "Tests/Arena.h"

#if WITH_DEV_AUTOMATION_TESTS

#include "City/BuildingData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"

namespace KaijuTest
{
	/** Mean sizes from the plan's table */
	inline ADestructibleBuilding* Put(FArena& Arena, EBuildingClass Class, const FVector& At, double Height = 0.0, const FVector2D& Size = FVector2D(34.0, 44.0))
	{
		const double Tall = Height > 0.0 ? Height : Class == EBuildingClass::Weak ? 30.0 : Class == EBuildingClass::Medium ? 90.0 : 200.0;
		const double Cut = Class == EBuildingClass::Weak ? 6.0 : Class == EBuildingClass::Medium ? 12.0 : 20.0;
		return ADestructibleBuilding::Spawn(*Arena.Wrapper.GetTestWorld(), *UBuildingData::MakeBlock(Class, Size, Tall, Cut), At * Kaiju::Metre);
	}

	inline UKaijuCitySubsystem& City(FArena& Arena) { return *Arena.Wrapper.GetTestWorld()->GetSubsystem<UKaijuCitySubsystem>(); }

	inline void Throw(AMonsterCharacter* Monster, const FVector& Velocity)
	{
		FStrikeOutcome Hit;
		Hit.Reaction = EHitReaction::Launch;
		Hit.Velocity = Velocity;
		Monster->GetMonsterMovement()->TakeHit(Hit);
	}

	inline FBuildingHit Blow(const FVector2D& Way, double Damage, double Push = 60.0)
	{
		FBuildingHit Out;
		Out.Direction = Way;
		Out.Damage = Damage;
		Out.Push = Push;
		Out.Height = 30.0;
		return Out;
	}
}

#endif
