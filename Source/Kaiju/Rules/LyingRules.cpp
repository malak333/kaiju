#include "Rules/LyingRules.h"

namespace
{
	/** What a degree of turning, and a metre of its trunk or of an arm that stays in a wall, count for, in metres of sliding */
	constexpr double TurnCosts = 0.2;
	constexpr double TrunkCosts = 8.0;
	constexpr double ArmCosts = 2.0;
	/** So much better another way has to be than the one it is taking */
	constexpr double WorthIt = 4.0;
	constexpr double TurnBy = 15.0;
	constexpr double Free = -1e9;

	double HalfOf(const FFootprint& Print, const FVector2D& Side) { return FMath::Abs(Side.X) * Print.Half.X + FMath::Abs(Side.Y) * Print.Half.Y; }

	/** How far the deepest of these places has to go to come out of a house on this side. Below 0 they are all in front of that wall. */
	double DeepBehind(const FLyingWall& Wall, const FVector2D& Side, TConstArrayView<FVector> Places, double Flesh)
	{
		double Deep = Free;
		for (const FVector& Place : Places)
		{
			const FVector2D Local = Wall.Print.ToLocal(FVector2D(Place));
			const double Past = FMath::Max(0.0, FMath::Abs(FVector2D::CrossProduct(Side, Local)) - HalfOf(Wall.Print, FVector2D(Side.Y, Side.X)));
			if (Place.Z < Wall.Top && Past <= Flesh)
			{
				Deep = FMath::Max(Deep, HalfOf(Wall.Print, Side) + FMath::Sqrt(Flesh * Flesh - Past * Past) - (Local | Side));
			}
		}
		return Deep;
	}

	/** One wall that it has to come out of, and how far its trunk and its arms are in there */
	struct FPush
	{
		FVector2D Way = FVector2D::ZeroVector;
		double Trunk = Free;
		double Arms = Free;

		double Deep() const { return FMath::Max(Trunk, Arms); }
	};
	using FPushes = TArray<FPush, TInlineAllocator<16>>;

	/** What every wall wants of it if it had come round this far */
	FPushes PushesOn(const FLyingBody& Body, TConstArrayView<FLyingWall> Walls, double Turn)
	{
		const auto Round = [&](const TArray<FVector>& Places)
		{
			TArray<FVector, TInlineAllocator<96>> Now;
			for (const FVector& Place : Places)
			{
				Now.Add(FVector(Body.Middle + (FVector2D(Place) - Body.Middle).GetRotated(Turn), Place.Z));
			}
			return Now;
		};
		const auto Trunk = Round(Body.Trunk), Arms = Round(Body.Arms);
		FPushes Pushes;
		for (const FLyingWall& Wall : Walls)
		{
			const FVector2D Here = Wall.Print.ToLocal(Body.Middle);
			const bool bInside = Wall.Print.Distance(Body.Middle) <= 0.0;
			FPush Least;
			double Deep = -Free;
			for (const FVector2D& Side : { FVector2D(1, 0), FVector2D(-1, 0), FVector2D(0, 1), FVector2D(0, -1) })
			{
				// Back to a side its middle is on, never out through the house.
				if (!bInside && (Here | Side) <= HalfOf(Wall.Print, Side))
				{
					continue;
				}
				const FPush Push { Side.GetRotated(Wall.Print.Yaw), DeepBehind(Wall, Side, Trunk, Body.Flesh), DeepBehind(Wall, Side, Arms, Body.Flesh) };
				if (Push.Deep() < Deep)
				{
					Deep = Push.Deep();
					Least = Push;
				}
			}
			Pushes.Add(Least);
		}
		return Pushes;
	}

	FVector2D SlideOut(const FPushes& Pushes)
	{
		// How far the walls push it along x and along y, up and down. Below 0 that is the room there is.
		double Up[2] = { Free, Free }, Down[2] = { Free, Free };
		FVector2D Slide = FVector2D::ZeroVector;
		for (int32 Axis = 0; Axis < 2; ++Axis)
		{
			for (const FPush& Push : Pushes)
			{
				if (const double Part = FMath::Abs(Push.Way[Axis]), Deep = Push.Deep(); Part > 0.05 && Deep > Free)
				{
					double& Far = (Push.Way[Axis] > 0.0 ? Up : Down)[Axis];
					Far = FMath::Max(Far, Deep > 0.0 ? Deep * Part : Deep / Part);
				}
			}
			const bool bNarrow = Up[Axis] + Down[Axis] > 0.0;
			Slide[Axis] = bNarrow ? (Up[Axis] - Down[Axis]) * 0.5 : Up[Axis] > 0.0 ? Up[Axis] : FMath::Min(0.0, -Down[Axis]);
		}
		return Slide;
	}
}

TArray<FVector> FLyingBody::Below(double Height) const
{
	TArray<FVector> Low = Trunk;
	Low.Append(Arms);
	Low.RemoveAll([&](const FVector& Place) { return Place.Z >= Height; });
	return Low;
}

FVector KaijuRules::LandsAt(const FLyingBody& Attacker, const FLyingBody& Body, double Thick)
{
	const FVector2D Way = WayOf(Body.Middle - Attacker.Middle);
	FVector Fist(Attacker.Middle, 0.0);
	double Far = -1e9;
	for (const FVector& Place : Attacker.Below(1e9))
	{
		if (const double Reaches = FVector2D(Place) - Attacker.Middle | Way; Reaches > Far)
		{
			Far = Reaches;
			Fist = Place;
		}
	}
	// It may be deep in there by now. It went in on the side it came from.
	const FVector From = Fist - FVector(Way * Thick, 0.0);
	FVector At = Fist;
	double Least = 1e9;
	const auto Try = [&](const TArray<FVector>& Places, double Skin)
	{
		for (const FVector& Place : Places)
		{
			if (const double Between = FVector::Dist(Place, Fist) - Skin; Between < Least)
			{
				Least = Between;
				// Or it is not quite there yet, because blows reach a little further than they look.
				At = Place + (From - Place).GetSafeNormal(UE_DOUBLE_SMALL_NUMBER, FVector(-Way, 0.0)) * (Skin + FMath::Clamp(Between, 0.0, Thick * 0.4));
			}
		}
	};
	Try(Body.Trunk, Thick);
	Try(Body.Arms, Thick * 0.6);
	return At;
}

double KaijuRules::DeepIn(const FLyingBody& Body, TConstArrayView<FLyingWall> Walls)
{
	double Deep = 0.0;
	for (const FPush& Push : PushesOn(Body, Walls, 0.0))
	{
		Deep = FMath::Max(Deep, Push.Deep());
	}
	return Deep;
}

FVector2D KaijuRules::SlideOutOf(const FLyingBody& Body, TConstArrayView<FLyingWall> Walls, double Turn)
{
	return SlideOut(PushesOn(Body, Walls, Turn));
}

double KaijuRules::TurnOutOf(const FLyingBody& Body, TConstArrayView<FLyingWall> Walls, double Turning, bool bFlies)
{
	if (Turning == 0.0 && DeepIn(Body, Walls) <= 0.0)
	{
		return 0.0;
	}
	const auto Cost = [&](double Turn)
	{
		const FPushes Pushes = PushesOn(Body, Walls, Turn);
		const FVector2D Slide = bFlies ? FVector2D::ZeroVector : SlideOut(Pushes);
		double Trunk = 0.0, Arms = 0.0;
		for (const FPush& Push : Pushes)
		{
			Trunk = FMath::Max(Trunk, Push.Trunk - (Slide | Push.Way));
			Arms = FMath::Max(Arms, Push.Arms - (Slide | Push.Way));
		}
		return Slide.Size() + Trunk * TrunkCosts + Arms * ArmCosts + FMath::Abs(Turn) * TurnCosts;
	};
	double Best = Turning, Least = Cost(Turning) - WorthIt;
	for (double Turn = 0.0; Turn <= 90.0; Turn += TurnBy)
	{
		for (const double One : { Turn, -Turn })
		{
			if (const double Costs = Cost(One); Costs < Least)
			{
				Least = Costs;
				Best = One;
			}
		}
	}
	return Best;
}
