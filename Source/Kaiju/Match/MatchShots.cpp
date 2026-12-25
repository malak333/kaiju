#include "Match/MatchShots.h"
#include "Camera/CameraTypes.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "City/StreetProps.h"
#include "Engine/World.h"
#include "KaijuUnits.h"
#include "Match/FallDanger.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"

namespace
{
	constexpr int32 Ways = 72;
	constexpr double FlightTime = 16.0;
	constexpr double VisitTime = 9.0;
	constexpr double FadeTime = 0.7;
	/** One round of the flight takes this long. */
	constexpr double RoundTime = 150.0;
	/** Seconds the intro stays with each monster */
	constexpr double IntroShot = 1.2;
	/** It starts from black, because light needs a moment to spread in a city that was just loaded. */
	constexpr double IntroFade = 0.6;
	/** Share of the wanted distance that has to be free for a picture from the street */
	constexpr double TooClose = 0.6;
	/** Nothing thin stands this near to a scene's camera. Metres. */
	constexpr double LensRoom = 24.0;
	/** Someone who comes to rest further from where it was awaited gets a picture of its own. Metres. */
	constexpr double WrongPlace = 30.0;
	constexpr double Lens = 52.0;
	/** In a narrow street a picture of someone who stands gets wider instead, up to this much. */
	constexpr double WidestLens = 1.5;
	/** What the black bars of a scene leave of its height */
	constexpr double BetweenBars = 0.86;
	/** Degrees above its edge that a picture still takes in for someone's head. It tilts up for this share of them, and gets wider for the rest, so whoever lies in the street stays in it. */
	constexpr double MostTakenIn = 14.0;
	constexpr double TiltShare = 0.7;

	/** How far the camera can go to both sides of a way, in degrees */
	double Widest(const double (&Room)[Ways], int32 I)
	{
		int32 Steps = 1;
		while (Steps < 4 && Room[(I + Steps) % Ways] > 0.99 && Room[(I + Ways - Steps) % Ways] > 0.99)
		{
			++Steps;
		}
		return (Steps - 1) * 360.0 / Ways * 0.9;
	}

	bool InTheWay(const UWorld& World, const FVector& From, const FVector& To, double Wide, FHitResult& Hit)
	{
		FCollisionObjectQueryParams Types(ECC_WorldStatic);
		Types.AddObjectTypesToQuery(ECC_Building);
		Types.AddObjectTypesToQuery(ECC_Rubble);
		return World.SweepSingleByObjectType(Hit, From * Kaiju::Metre, To * Kaiju::Metre, FQuat::Identity, Types, FCollisionShape::MakeSphere(Wide * Kaiju::Metre));
	}

	/** Where the feet of someone who was thrown come to rest: as far along the street as the throw goes, or at the first wall that holds. */
	FVector RestsAt(const UWorld& World, const AMonsterCharacter& Who)
	{
		const UMonsterMovementComponent& Legs = *Who.GetMonsterMovement();
		const FVector Feet = Who.GetFeet() / Kaiju::Metre;
		const FVector Throw = Legs.Velocity / Kaiju::Metre;
		const double Speed = Throw.Size2D();
		if (Legs.GetFight().State != EMonsterState::Launched || Speed < 1.0)
		{
			return Feet;
		}
		const FVector Way = Throw.GetSafeNormal2D();
		const double Gravity = FMath::Max(1.0, -Legs.GetGravityZ() / Kaiju::Metre);
		FHitResult Hit;
		const FVector Top = Who.GetFeet() + FVector(0, 0, Kaiju::Metre);
		const bool bStreet = World.LineTraceSingleByObjectType(Hit, Top, Top - FVector(0, 0, 200.0 * Kaiju::Metre), FCollisionObjectQueryParams(ECC_WorldStatic));
		const double Above = bStreet ? FMath::Max(0.0, Feet.Z - Hit.ImpactPoint.Z / Kaiju::Metre) : 0.0;
		const double Flies = (Throw.Z + FMath::Sqrt(FMath::Square(Throw.Z) + 2.0 * Gravity * Above)) / Gravity;
		const double Slides = FMath::Square(Speed * Legs.GetFightStats().TouchdownKeep) / (2.0 * FMath::Max(1.f, Legs.GetFightStats().SlideBrake));
		double Far = Speed * Flies + Slides;

		const double Radius = Who.GetData()->Radius;
		const FVector Middle = Feet + FVector(0, 0, Who.GetData()->Height * 0.5 - Above);
		if (World.SweepSingleByObjectType(Hit, Middle * Kaiju::Metre, (Middle + Way * Far) * Kaiju::Metre, FQuat::Identity, FCollisionObjectQueryParams(ECC_WorldStatic), FCollisionShape::MakeSphere(Radius * Kaiju::Metre)))
		{
			Far = Hit.Distance / Kaiju::Metre;
		}
		if (const UKaijuCitySubsystem* City = World.GetSubsystem<UKaijuCitySubsystem>())
		{
			for (const ADestructibleBuilding* Building : City->GetBuildings())
			{
				if (!Building || !Building->IsStanding() || KaijuRules::GoesThrough(City->ToughnessOf(*Building), Speed) || Building->GetFootprint().Distance(FVector2D(Feet)) > Far + Radius)
				{
					continue;
				}
				for (double At = 0.0; At < Far; At += 2.0)
				{
					Far = Building->GetFootprint().Distance(FVector2D(Feet + Way * At)) < Radius ? At : Far;
				}
			}
		}
		return Feet + Way * Far - FVector(0, 0, Above);
	}
}

void FMatchShots::Advance(double Dt)
{
	Time += Dt;
	const AMonsterCharacter* Loser = View == EMatchView::Knockout ? Last.Who.Get() : nullptr;
	if (Loser && Last.Awaits.IsSet() && Loser->GetMonsterMovement()->GetFight().State == EMonsterState::Fallen)
	{
		const FVector Feet = Loser->GetFeet() / Kaiju::Metre;
		if (FVector::Dist2D(Feet, Last.Awaits.GetValue()) > WrongPlace)
		{
			Last = FindFall(*Loser->GetWorld(), Loser, Feet, Last.Yaw, Winning.Get());
		}
	}
}

FMatchShots::FArc FMatchShots::FindFall(const UWorld& World, const AMonsterCharacter* Loser, const FVector& Rest, double Yaw, const AMonsterCharacter* Winner) const
{
	// From the side and from above, where houses don't hide someone who lies in the street.
	FArc Arc = FindArc(World, Loser, Rest, 2.6, { Yaw }, 1.15, Winner, true);
	Arc.Awaits = Rest;
	return Arc;
}

void FMatchShots::Start(const UWorld& World, EMatchView InView, const AMonsterCharacter* const (&Monsters)[2], int32 Winner)
{
	View = InView;
	Time = 0.0;
	if (View == EMatchView::Own || !Monsters[0] || !Monsters[1])
	{
		View = EMatchView::Own;
		return;
	}
	if (View == EMatchView::Title)
	{
		FindFlight(World, Monsters);
	}
	if (View == EMatchView::Knockout || View == EMatchView::Result)
	{
		// Whoever goes down, and afterwards whoever stands.
		const int32 Who = View == EMatchView::Knockout ? (Winner == 0 ? 1 : 0) : FMath::Max(0, Winner);
		const FVector Between = Monsters[1 - Who]->GetFeet() - Monsters[Who]->GetFeet();
		Winning = Monsters[1 - Who];
		Last = View == EMatchView::Knockout ? FindFall(World, Monsters[Who], RestsAt(World, *Monsters[Who]), Between.Rotation().Yaw + 65.0, Monsters[1 - Who])
			: FindArc(World, Monsters[Who], Monsters[Who]->GetFeet() / Kaiju::Metre, 2.1, BestSide(*Monsters[Who]), 0.16, Monsters[1 - Who]);
		return;
	}
	for (int32 I = 0; I < 2; ++I)
	{
		Arcs[I] = FindArc(World, Monsters[I], Monsters[I]->GetFeet() / Kaiju::Metre, 2.1, BestSide(*Monsters[I]));
	}
}

FMatchShots::FSide FMatchShots::BestSide(const AMonsterCharacter& Who)
{
	// A wolf shows her shape from the side, a giant his from the front. Left or right doesn't matter.
	const bool bLong = Who.GetData()->Front > Who.GetData()->Radius;
	return { Who.GetActorRotation().Yaw, bLong ? 58.0 : 20.0, bLong ? 14.0 : 18.0 };
}

FMatchShots::FArc FMatchShots::FindArc(const UWorld& World, const AMonsterCharacter* Who, const FVector& Feet, double Far, const FSide& Side, double Up, const AMonsterCharacter* Other, bool bLies) const
{
	FArc Arc;
	Arc.Who = Who;
	// A wolf is longer than she is high.
	const double Size = FMath::Max<double>(Who->GetData()->Height, Who->GetData()->Front * 2.0 + 6.0);
	Arc.Distance = Size * Far;
	Arc.Height = FMath::Max(6.0, Size * Up);
	// Her head is well above her shoulders.
	Arc.AimHeight = bLies ? Who->GetData()->Height * 0.3 : Who->GetData()->Height * (Who->GetData()->Front > Who->GetData()->Radius ? 0.68 : 0.54);

	const FVector Along = Who->GetActorForwardVector();
	const UMonsterData& Body = *Who->GetData();
	const bool bLong = Body.Front > Body.Radius && !bLies;
	Arc.AimAhead = bLong ? (Body.Front - Body.Back) * 0.5 : 0.0;
	const FVector Head = Feet + Along * Body.Front * 1.1 + FVector(0, 0, Body.Height);
	const FVector Tail = Feet - Along * Body.Back * 1.6 + FVector(0, 0, Body.Height * 0.7);

	double Room[Ways], Leaves[Ways];
	for (int32 I = 0; I < Ways; ++I)
	{
		const FVector Way = FRotator(0.0, 360.0 * I / Ways, 0.0).Vector();
		// Someone who lies against a wall is still seen from above.
		const FVector From = Feet + FVector(0, 0, FMath::Max(Arc.AimHeight, Size * 0.4));
		const FVector Low = Feet + FVector(0, 0, 4.0);
		const FVector To = Feet + Way * Arc.Distance + FVector(0, 0, Arc.Height);
		FHitResult Hit;
		Room[I] = InTheWay(World, From, To, bLies ? 0.5 : 3.0, Hit) ? Hit.Time : 1.0;
		if (bLies && InTheWay(World, Low, To, 0.5, Hit))
		{
			// A roof can hide someone who lies in the street although it wouldn't hide them standing.
			Room[I] = FMath::Min<double>(Room[I], Hit.Time);
		}
		// A wolf whose head is behind a corner is no picture. Her tail may be, if there is nothing better.
		const bool bHead = !bLong || !InTheWay(World, Head, To, 2.0, Hit) || Hit.bStartPenetrating;
		Room[I] = bHead ? Room[I] : FMath::Min<double>(Room[I], Hit.Time);
		const bool bTail = !bLong || !InTheWay(World, Tail, To, 1.0, Hit) || Hit.bStartPenetrating;
		Leaves[I] = AStreetProps::Hides(World, To, Feet, Size, Body.Height) + (bTail ? 0.0 : 0.3);
		if (Leaves[I] > 0.25)
		{
			// Fine to look from, but not to swing to.
			Room[I] = FMath::Min(Room[I], 0.985);
		}
		if (KaijuFalls::DangerAt(World, FVector2D(To), 12.0, Arc.Height))
		{
			// A house is on its way down to this place.
			Room[I] *= 0.3;
		}
		if (Other)
		{
			// Nobody wants to see the back of the winner instead of the loser.
			const FVector2D At = FVector2D(Other->GetFeet()) / Kaiju::Metre;
			const double Covers = FMath::Sqrt(FMath::PointDistToSegmentSquared(FVector(At, 0.0), FVector(FVector2D(Feet), 0.0), FVector(FVector2D(To), 0.0)));
			Room[I] = FMath::Min(Room[I], FMath::GetMappedRangeValueClamped(FVector2D(10.0, 24.0), FVector2D(0.2, 1.0), Covers - Other->GetData()->Radius));
		}
	}
	double Best = -1e9, Clear = 0.0;
	for (int32 I = 0; I < Ways; ++I)
	{
		const double Least = FMath::Min3(Room[I], Room[(I + 1) % Ways], Room[(I + Ways - 1) % Ways]);
		const double Turned = FMath::Max(0.0, FMath::Abs(FMath::Abs(FMath::FindDeltaAngleDegrees(Side.Yaw, 360.0 * I / Ways)) - Side.Aside) - Side.Free);
		const double Value = Least * (bLies ? 8.0 : 3.0) - Turned / (Side.Aside > 0.0 ? 30.0 : 90.0) - Leaves[I] * 2.5;
		if (Value > Best)
		{
			Best = Value;
			Clear = Least;
			Arc.Yaw = 360.0 * I / Ways;
			Arc.Swing = Least > 0.99 ? Widest(Room, I) : 3.0;
			Arc.Distance = Size * Far * FMath::Clamp(Least, 0.45, 1.0);
			Arc.Wider = bLies ? 1.0 : FMath::Clamp(Size * Far / Arc.Distance, 1.0, WidestLens);
		}
	}
	if (Clear < TooClose && Up < 0.5)
	{
		// Walled in on every side: then from above the roofs.
		return FindArc(World, Who, Feet, Far, Side, 1.0, Other, bLies);
	}
	for (int32 I = 0; I <= 4; ++I)
	{
		const FVector Camera = Feet + StandsAt(Arc, I * 0.25, 1.05);
		if (Up < 0.5)
		{
			AStreetProps::ClearLens(World, Camera, LensRoom);
		}
		// Someone who went down lies there, and is not half as high.
		AStreetProps::ClearView(World, Camera, Feet, Size, Body.Height * (bLies ? 0.4 : 1.0));
	}
	return Arc;
}

void FMatchShots::FindFlight(const UWorld& World, const AMonsterCharacter* const (&Monsters)[2])
{
	const FVector A = Monsters[0]->GetFeet() / Kaiju::Metre, B = Monsters[1]->GetFeet() / Kaiju::Metre;
	Center = FVector2D(A + B) * 0.5;
	Ground = FMath::Min(A.Z, B.Z);
	double Roofs[FlightPoints];
	for (int32 I = 0; I < FlightPoints; ++I)
	{
		const FVector2D At = Center + FVector2D(Radius, 0.0).GetRotated(360.0 * I / FlightPoints);
		FHitResult Hit;
		const bool bHit = InTheWay(World, FVector(At, Ground + 420.0), FVector(At, Ground), 20.0, Hit);
		Roofs[I] = FMath::Max(75.0, (bHit ? Hit.ImpactPoint.Z / Kaiju::Metre - Ground : 0.0) + 28.0);
	}
	// It starts to climb early enough, and never jerks.
	for (int32 I = 0; I < FlightPoints; ++I)
	{
		double Highest = 0.0;
		for (int32 J = -3; J <= 3; ++J)
		{
			Highest = FMath::Max(Highest, Roofs[(I + J + FlightPoints) % FlightPoints]);
		}
		Heights[I] = Highest;
	}
	for (int32 Pass = 0; Pass < 3; ++Pass)
	{
		double Smooth[FlightPoints];
		for (int32 I = 0; I < FlightPoints; ++I)
		{
			Smooth[I] = (Heights[(I + FlightPoints - 1) % FlightPoints] + Heights[I] * 2.0 + Heights[(I + 1) % FlightPoints]) * 0.25;
		}
		FMemory::Memcpy(Heights, Smooth, sizeof(Heights));
	}
}

FVector FMatchShots::StandsAt(const FArc& Arc, double Share, double Closer)
{
	const double Yaw = Arc.Yaw + Arc.Swing * (Share * 2.0 - 1.0);
	return FRotator(0.0, Yaw, 0.0).Vector() * Arc.Distance * Closer + FVector(0, 0, Arc.Height);
}

void FMatchShots::LookAlong(const FArc& Arc, double Share, double Closer, double Aside, FMinimalViewInfo& Out) const
{
	const AMonsterCharacter* Who = Arc.Who.Get();
	if (!Who)
	{
		return;
	}
	const FVector Feet = Who->GetFeet() / Kaiju::Metre;
	const FVector Stands = StandsAt(Arc, Share, Closer);
	const FVector Camera = Arc.Awaits.Get(Feet) + Stands;
	const FVector ToWho = Feet + Who->GetActorForwardVector() * Arc.AimAhead + FVector(0, 0, Arc.AimHeight) - Camera;
	FRotator Look = ToWho.Rotation();
	Look.Yaw += Aside;
	Out.Location = Camera * Kaiju::Metre;
	Out.Rotation = Look;
	// Someone who is still far away is drawn nearer.
	Out.FOV = Lens * FMath::Clamp(Stands.Size() / FMath::Max(1.0, ToWho.Size()), 0.45, 1.0);
	Out.FOV = FMath::RadiansToDegrees(FMath::Atan(FMath::Tan(FMath::DegreesToRadians(Out.FOV * 0.5)) * Arc.Wider)) * 2.0;
}

void FMatchShots::LookFromAbove(double Turn, FMinimalViewInfo& Out) const
{
	const double At = FMath::Frac(Turn) * FlightPoints;
	const int32 I = FMath::FloorToInt(At);
	const double Height = FMath::CubicInterp(Heights[I % FlightPoints], 0.0, Heights[(I + 1) % FlightPoints], 0.0, At - I);
	const FVector Camera(Center + FVector2D(Radius, 0.0).GetRotated(360.0 * Turn), Ground + Height);
	Out.Location = Camera * Kaiju::Metre;
	// Past the middle, not at it: a flight goes somewhere.
	const FVector Aim(Center + FVector2D(Radius * 0.35, 0.0).GetRotated(360.0 * Turn + 120.0), Ground + 15.0);
	Out.Rotation = (Aim - Camera).Rotation();
	Out.FOV = 62.f;
}

void FMatchShots::TakeIn(const AMonsterCharacter* Who, double Share, FMinimalViewInfo& Out)
{
	if (!Who || Who->GetMonsterMovement()->GetFight().bBeaten)
	{
		return;
	}
	const UMonsterData& Body = *Who->GetData();
	const FVector Head = Who->GetFeet() + (Who->GetActorForwardVector() * Body.Front + FVector(0, 0, Body.Height + 4.0)) * Kaiju::Metre;
	const FVector Seen = Out.Rotation.UnrotateVector(Head - Out.Location);
	if (Seen.X <= 0.0)
	{
		return;
	}
	const double Wide = FMath::Tan(FMath::DegreesToRadians(Out.FOV * 0.5));
	const double Edge = FMath::Atan(Wide / Out.AspectRatio * BetweenBars);
	// Someone at the side of the picture doesn't jerk it when they come into it.
	const double InIt = FMath::GetMappedRangeValueClamped(FVector2D(0.85, 1.25), FVector2D(1.0, 0.0), FMath::Abs(Seen.Y) / Seen.X / Wide);
	const double Missing = FMath::Clamp(FMath::RadiansToDegrees(FMath::Atan(Seen.Z / Seen.X) - Edge), 0.0, MostTakenIn) * InIt * Share;
	Out.Rotation.Pitch += Missing * TiltShare;
	Out.FOV = FMath::RadiansToDegrees(FMath::Atan(FMath::Tan(Edge + FMath::DegreesToRadians(Missing * (1.0 - TiltShare))) * Out.AspectRatio / BetweenBars)) * 2.0;
}

bool FMatchShots::Look(FMinimalViewInfo& Out, double& Fade) const
{
	Fade = 0.0;
	Out.AspectRatio = 16.f / 9.f;
	Out.PerspectiveNearClipPlane = 50.f;
	const double Arrives = 1.0 - FMath::Exp(-Time * 1.4);
	switch (View)
	{
	case EMatchView::Title:
	{
		const double Whole = FlightTime + VisitTime * 2.0;
		const double Now = FMath::Fmod(Time, Whole);
		const int32 Shot = Now < FlightTime ? 0 : Now < FlightTime + VisitTime ? 1 : 2;
		const double In = Shot == 0 ? Now : Now - FlightTime - (Shot - 1) * VisitTime;
		const double Long = Shot == 0 ? FlightTime : VisitTime;
		Fade = FMath::Clamp(1.0 - FMath::Min(In, Long - In) / FadeTime, 0.0, 1.0);
		if (Shot == 0)
		{
			LookFromAbove((FMath::FloorToDouble(Time / Whole) * 0.37 * RoundTime + Now) / RoundTime + 0.1, Out);
		}
		else
		{
			LookAlong(Arcs[Shot - 1], In / Long, 1.0, -9.0, Out);
		}
		return true;
	}
	case EMatchView::Golem:
	case EMatchView::Fenrir:
	{
		const FArc& Arc = Arcs[View == EMatchView::Golem ? 0 : 1];
		LookAlong(Arc, 0.5 + 0.5 * FMath::Sin(Time * 0.16), 1.12 - 0.12 * Arrives, -10.0, Out);
		return true;
	}
	case EMatchView::Intro:
	{
		const int32 Who = Time < IntroShot ? 0 : 1;
		const double In = Time - Who * IntroShot;
		if (In >= IntroShot)
		{
			return false;
		}
		Fade = FMath::Clamp(1.0 - Time / IntroFade, 0.0, 1.0);
		LookAlong(Arcs[Who], In / IntroShot * 0.5, 1.16 - In * 0.07, 0.0, Out);
		return true;
	}
	case EMatchView::Knockout:
		LookAlong(Last, FMath::Min(1.0, Time / 6.0), 1.05 - 0.15 * Arrives, 0.0, Out);
		// As long as the loser is still far away the picture is its alone.
		TakeIn(Winning.Get(), FMath::GetMappedRangeValueClamped(FVector2D(0.7, 1.0), FVector2D(0.0, 1.0), Out.FOV / Lens), Out);
		return true;
	case EMatchView::Result:
		LookAlong(Last, 0.5 + 0.5 * FMath::Sin(Time * 0.14), 1.1 - 0.1 * Arrives, -10.0, Out);
		TakeIn(Last.Who.Get(), 1.0, Out);
		return true;
	default:
		return false;
	}
}

int32 FMatchShots::IntroMonster() const
{
	return Time < IntroShot ? 0 : 1;
}

double FMatchShots::IntroShare() const
{
	return FMath::Clamp((Time - IntroMonster() * IntroShot) / IntroShot, 0.0, 1.0);
}
