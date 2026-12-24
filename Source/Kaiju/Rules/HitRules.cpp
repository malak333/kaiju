#include "Rules/HitRules.h"

namespace KaijuRules
{
	float LaunchSpeed(float MoveSpeed, float AttackerMass, float VictimMass)
	{
		if (!ensure(AttackerMass > 0.f && VictimMass > 0.f))
		{
			return 0.f;
		}
		return FMath::Max(MoveSpeed, 0.f) * FMath::Sqrt(AttackerMass / VictimMass);
	}

	float CrashDamage(float ImpactSpeed)
	{
		return FMath::Max(ImpactSpeed - SafeImpactSpeed, 0.f) * CrashDamagePerSpeed;
	}

	float HitPause(float Damage)
	{
		// 25 is Fenrir's bite and 160 her third-gear Pounce, the ends of the damage range in the move sets.
		return FMath::GetMappedRangeValueClamped(FVector2f(25.f, 160.f), FVector2f(0.05f, 0.15f), Damage);
	}
}
