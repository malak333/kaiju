#include "Match/FallDanger.h"
#include "City/CityData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Engine/World.h"

namespace
{
	/** The city touches a monster at this share of its height. */
	constexpr double HeadHeight = 0.8;
	constexpr double LongestLook = 8.0;

	double TimeUntil(const FBuildingFallStats& Stats, FBuildingFall Fall, double Angle)
	{
		const double From = Fall.Time;
		while (Fall.Angle < Angle && Fall.Time - From < LongestLook)
		{
			Fall.Advance(Stats);
		}
		return Fall.Time - From;
	}
}

FFallDanger KaijuFalls::DangerAt(const UWorld& World, const FVector2D& At, double Radius, double Height, const AActor* Who)
{
	FFallDanger Danger;
	const UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>();
	for (const ADestructibleBuilding* Building : City ? City->GetBuildings() : TConstArrayView<TObjectPtr<ADestructibleBuilding>>())
	{
		if (!Building || Building->GetState() != EBuildingState::Falling || (Who && Building->IsDoneWith(*Who)))
		{
			continue;
		}
		const FFallingPiece& Piece = Building->GetPiece();
		const FVector2D Place = Piece.AheadAndAside(At);
		const double Side = Piece.HalfWidth + Radius;
		const double Reach = Piece.Reach() + Radius;
		if (Place.X < -Radius || Place.X > Reach || FMath::Abs(Place.Y) > Side)
		{
			continue;
		}
		const double Touches = Piece.AngleAtContact(FMath::Max(0.0, Place.X - Radius * 0.5), Height * HeadHeight);
		const double Time = TimeUntil(City->GetData().Fall, Building->GetFall(), Touches >= 0.0 ? Touches : Piece.LandingAngle());
		if (Danger.Building && Time >= Danger.TimeLeft)
		{
			continue;
		}
		Danger.Building = Building;
		Danger.TimeLeft = Time;
		const FVector2D Aside(-Piece.Direction.Y, Piece.Direction.X);
		const double ToSide = Side - FMath::Abs(Place.Y);
		const double ToEnd = Reach - Place.X;
		// Out at the far end only if that is much nearer: running away along the fall is what gets people crushed.
		const bool bSide = ToSide < ToEnd * 2.0;
		Danger.WayOut = bSide ? Aside * (Place.Y >= 0.0 ? 1.0 : -1.0) : Piece.Direction;
		Danger.Distance = bSide ? ToSide : ToEnd;
	}
	return Danger;
}

bool KaijuFalls::WouldCover(const ADestructibleBuilding& Building, const FVector2D& Direction, const FVector2D& At, double Margin)
{
	const FFallingPiece Piece = KaijuRules::MakePiece(Building.GetFootprint(), Direction, Building.GetHeight(), Building.GetCut());
	const FVector2D Place = Piece.AheadAndAside(At);
	return Place.X > 0.0 && Place.X < Piece.Reach() && FMath::Abs(Place.Y) < Piece.HalfWidth + Margin;
}
