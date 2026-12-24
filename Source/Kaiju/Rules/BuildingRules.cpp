#include "Rules/BuildingRules.h"

namespace
{
	constexpr double Gravity = 9.81;
	/** Two things only meet if they overlap by more than this, sideways, in metres. */
	constexpr double GrazingWidth = 3.0;
	/** Damage a crashing body does to a building for each m/s, for a monster of mass 1. */
	constexpr double CrashShare = 2.0;
}

FVector2D FFootprint::ToLocal(const FVector2D& Point) const
{
	return (Point - Center).GetRotated(-Yaw);
}

FVector2D FFootprint::Nearest(const FVector2D& Point) const
{
	const FVector2D Local = ToLocal(Point);
	return Center + FVector2D(FMath::Clamp(Local.X, -Half.X, Half.X), FMath::Clamp(Local.Y, -Half.Y, Half.Y)).GetRotated(Yaw);
}

double FFootprint::Distance(const FVector2D& Point) const
{
	return FVector2D::Distance(Nearest(Point), Point);
}

double FFootprint::HalfAlong(const FVector2D& Direction) const
{
	const FVector2D Local = Direction.GetRotated(-Yaw);
	return Half.X * FMath::Abs(Local.X) + Half.Y * FMath::Abs(Local.Y);
}

double FFootprint::EdgeAlong(const FVector2D& Direction) const
{
	const FVector2D Local = Direction.GetRotated(-Yaw);
	return FMath::Min(Half.X / FMath::Max(FMath::Abs(Local.X), 1e-6), Half.Y / FMath::Max(FMath::Abs(Local.Y), 1e-6));
}

double FFallingPiece::LandingAngle() const
{
	return UE_DOUBLE_HALF_PI + FMath::Asin(FMath::Min(Cut / FMath::Max(Length, 1.0), 0.6));
}

double FFallingPiece::Reach() const
{
	return Length * FMath::Sin(LandingAngle());
}

double FFallingPiece::AngleAtContact(double Ahead, double Height) const
{
	if (Ahead > Reach())
	{
		return -1.0;
	}
	Ahead = FMath::Max(Ahead, 0.0);
	const double Above = Height - Cut;
	// Its front face comes down on the top edge, or its tip runs into the side.
	const double Angle = FMath::Square(Ahead) + FMath::Square(Above) <= FMath::Square(Length) ? FMath::Atan2(Ahead, Above) : FMath::Asin(Ahead / Length);
	return FMath::Min(Angle, LandingAngle());
}

FVector2D FFallingPiece::AheadAndAside(const FVector2D& Point) const
{
	const FVector2D To = Point - Hinge;
	return FVector2D(To | Direction, To | FVector2D(-Direction.Y, Direction.X));
}

double FFallingPiece::AheadTo(const FFootprint& Other) const
{
	const FVector2D Middle = AheadAndAside(Other.Center);
	const double Along = Other.HalfAlong(Direction);
	const double Across = Other.HalfAlong(FVector2D(-Direction.Y, Direction.X));
	if (FMath::Abs(Middle.Y) > HalfWidth + Across - GrazingWidth || Middle.X <= 0.0)
	{
		return -1.0;
	}
	const double Ahead = FMath::Max(0.0, Middle.X - Along);
	return Ahead < Reach() - GrazingWidth ? Ahead : -1.0;
}

void FBuildingFall::Advance(const FBuildingFallStats& Stats)
{
	const bool bWarned = !IsWarning();
	Time += Step;
	if (!bWarned)
	{
		// Leans a little, and a little more: enough to see which way it will go.
		const double Share = FMath::Min(Time / WarnTime, 1.0);
		Angle = FMath::DegreesToRadians(Stats.WarnLean) * Share * Share;
		Speed = StartSpeed;
		return;
	}
	Speed += Stats.Pull * Gravity / Stats.Stiffness(Height) * FMath::Sin(Angle) * Step;
	Angle += Speed * Step;
}

namespace KaijuRules
{
	double FallStartSpeed(const FBuildingFallStats& Stats, const FBuildingHit& Hit, double BuildingHeight)
	{
		const double High = 0.5 + FMath::Clamp(Hit.Height / BuildingHeight, 0.0, 1.0);
		return FMath::Clamp(Stats.SpeedPerPush * Hit.Push * High / Stats.Stiffness(BuildingHeight), 0.0, (double)Stats.MostStartSpeed);
	}

	bool GoesThrough(const FBuildingToughness& Toughness, double Speed)
	{
		return !Toughness.bStopsDead && Speed > Toughness.SpeedLoss;
	}

	double DamageToBuilding(double Speed, double Mass)
	{
		return CrashShare * FMath::Max(Speed, 0.0) * FMath::Sqrt(Mass);
	}

	EFallMeeting MeetBuilding(EBuildingClass Falling, EBuildingClass Standing, bool bStandingSurvives, int32 Chain, int32 LongestChain)
	{
		if (Falling < Standing)
		{
			return EFallMeeting::Stopped;
		}
		if (Falling == Standing && bStandingSurvives)
		{
			return EFallMeeting::Held;
		}
		return Chain < LongestChain ? EFallMeeting::KnocksOver : EFallMeeting::Stopped;
	}

	FFallingPiece MakePiece(const FFootprint& Footprint, const FVector2D& Direction, double Height, double Cut)
	{
		FFallingPiece Piece;
		Piece.Direction = KaijuRules::WayOf(Direction);
		Piece.Hinge = Footprint.Center + Piece.Direction * Footprint.EdgeAlong(Piece.Direction);
		Piece.Cut = Cut;
		Piece.Length = Height - Cut;
		Piece.HalfWidth = Footprint.HalfAlong(FVector2D(-Piece.Direction.Y, Piece.Direction.X));
		return Piece;
	}
}
