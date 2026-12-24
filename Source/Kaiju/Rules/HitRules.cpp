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

FVector2D KaijuRules::KeepApart(const FVector2D& TailA, const FVector2D& FrontA, double RadiusA, const FVector2D& TailB, const FVector2D& FrontB, double RadiusB)
{
	FVector OnA, OnB;
	FMath::SegmentDistToSegmentSafe(FVector(TailA, 0), FVector(FrontA, 0), FVector(TailB, 0), FVector(FrontB, 0), OnA, OnB);
	const FVector2D Between(OnA - OnB);
	const double Overlap = RadiusA + RadiusB - Between.Size();
	if (Overlap <= 0.0)
	{
		return FVector2D::ZeroVector;
	}
	// Bars that cross have no way out of their own; their middles do.
	const FVector2D Way = Between.Size() > 0.1 ? Between.GetSafeNormal() : ((TailA + FrontA) - (TailB + FrontB)).GetSafeNormal();
	return (Way.IsZero() ? FVector2D(1.0, 0.0) : Way) * Overlap;
}
