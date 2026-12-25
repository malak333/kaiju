#include "Body/MonsterBodyComponent.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "City/RubblePile.h"
#include "Components/CapsuleComponent.h"
#include "Engine/OverlapResult.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Monster/MonsterMovementComponent.h"
#include "Rules/HitRules.h"
#include "Rules/LyingRules.h"

// How the moves move a monster. FMonsterFight decides when; this decides where to, and asks the city.

namespace
{
	/** m/s, on the way to a wall to kick off, and the least a body keeps inside a building until it is out again */
	constexpr double FastestApproach = 130.0;
	constexpr double SlowestInside = 14.0;
	/** m/s. A runner this fast is out on the other side before anything has to push. */
	constexpr double RunsOutAlone = 20.0;
	/** Metres off a wall: room for her head while she comes round, and how near a wall takes its part off the stick */
	constexpr double HeadRoom = 5.0;
	constexpr double BesideWall = 6.0;
	/** Metres up the wall */
	constexpr double KickHeight = 8.0;
	/** A leap that finds no wall may still turn this far to the stick, in degrees. */
	constexpr double JumpTurn = 70.0;
	/** A wall further round than this is behind her. */
	constexpr double WallArc = 115.0;
	/** A monster in a roll starts with at least this much of its top speed. */
	constexpr double RollStart = 0.4;
	/** Shares of a Hurl: up by then, and coming down into the throw from then. */
	constexpr double LiftedBy = 0.45;
	constexpr double ThrowsFrom = 0.62;
	/** Seconds until a rival trails beside whoever drags it, at least and at most */
	constexpr double FastestRound = 0.35;
	constexpr double SlowestRound = 0.65;
	/** He digs his feet in to brace and to reach for rubble, instead of sliding on for as long as he would to stop. */
	constexpr double DigsIn = 2.5;
	/** Hopping aside with the stick doesn't count as a sharp turn until this long after it, in seconds. */
	constexpr double HopGrace = 0.6;

	/** Metres of its bones in a small house that break it, and how far off a wall can be in its way */
	constexpr double Crushes = 2.0;
	constexpr double LyingReach = 40.0;
	/** Seconds that it looks ahead in flight, to come round before it hits a wall */
	constexpr double FlightLooks = 0.5;

	/** How a heavy thing starts and stops: its speed at most, and what it gains and loses in a second */
	struct FGlide
	{
		double Fastest = 0.0;
		double Gains = 0.0;
		double Loses = 0.0;

		/** As much of the way as it covers in one step */
		double Step(double Left, double& Speed, double Dt) const
		{
			Speed = FMath::Min3(Speed + Gains * Dt, Fastest, FMath::Sqrt(2.0 * Loses * Left));
			return FMath::Min(Left, Speed * Dt);
		}
	};
	/** Out of a wall in m/s, round on the ground and round in the air in degrees/s */
	constexpr FGlide SlidesOut { 26.0, 160.0, 45.0 };
	constexpr FGlide ComesRound { 130.0, 900.0, 330.0 };
	constexpr FGlide Tumbles { 280.0, 1800.0, 1500.0 };
	constexpr FGlide RollsOver { 170.0, 700.0, 420.0 };

	double Ease(double Share) { return FMath::SmoothStep(0.0, 1.0, Share); }
	FVector2D WayTo(double Yaw) { return FVector2D(FRotator(0.0, Yaw, 0.0).Vector()); }
	double YawOf(const FVector2D& Way) { return FMath::RadiansToDegrees(FMath::Atan2(Way.Y, Way.X)); }

	/** Whether there is still something of it to be inside of */
	bool HasWalls(const ADestructibleBuilding& Building)
	{
		return Building.IsStanding() || (Building.IsSolid() && Building.GetClassOf() != EBuildingClass::Weak);
	}
}

bool UMonsterMovementComponent::IsLeaping() const
{
	return !IsMovingOnGround() && (Fight.Doing(FightStats, EMoveKind::Sidestep) || Fight.Doing(FightStats, EMoveKind::WallKick) || Fight.Doing(FightStats, EMoveKind::Pounce));
}

bool UMonsterMovementComponent::IsDragged() const
{
	return Fight.State == EMonsterState::Held && Holder.IsValid() && Holder->GetMonsterMovement()->GetFight().Doing(Holder->GetMonsterMovement()->GetFightStats(), EMoveKind::Drag);
}

FVector2D UMonsterMovementComponent::GetAim() const
{
	const FVector2D Stick = bHalted ? FVector2D::ZeroVector : FVector2D(Acceleration) / GetMaxAcceleration();
	return Stick.Size() > 0.1 ? Stick.GetSafeNormal() : WayTo(State.Yaw);
}

FVector2D UMonsterMovementComponent::Going() const
{
	return Velocity.Size2D() > Kaiju::Metre ? FVector2D(Velocity).GetSafeNormal() : WayTo(State.Yaw);
}

FFightSenses UMonsterMovementComponent::Sense() const
{
	const AMonsterCharacter& Monster = *CastChecked<AMonsterCharacter>(CharacterOwner);
	FFightSenses Now;
	Now.Speed = Velocity.Size2D() / Kaiju::Metre;
	Now.Gear = State.Gear;
	Now.bOnGround = IsMovingOnGround();
	Now.bWounded = Monster.GetHealthShare() < 1.0;
	Now.Ultimate = Monster.GetUltimate();
	if (FightStats.Signature.Kind == EMoveKind::Rebuild)
	{
		Now.bPile = NearestPile(FightStats.Signature) != nullptr;
	}
	return Now;
}

void UMonsterMovementComponent::TellNews()
{
	const TArray<TPair<EMonsterMove, EMoveNews>> Told = MoveTemp(Fight.News);
	Fight.News.Reset();
	for (const TPair<EMonsterMove, EMoveNews>& One : Told)
	{
		OnMove.Broadcast(One.Key, One.Value);
	}
}

void UMonsterMovementComponent::LimitInput(FMonsterMoveInput& Input) const
{
	Input.bSprint |= Fight.Unchained > 0.0;
	Input.Swing = Swing;
	Input.Stick = KaijuRules::StickBesideWall(Input.Stick, Going(), WallBeside);
	if (!Fight.IsBusy())
	{
		return;
	}
	const FMonsterSpecial* Special = FightStats.Special(Fight.Move);
	if (!Special)
	{
		if (Fight.bHolding)
		{
			// Held back with the arm out he can still turn to aim, and shuffle.
			Input.Stick = bHalted ? FVector2D::ZeroVector : FVector2D(Acceleration) / GetMaxAcceleration();
			Input.bSprint = false;
			Input.SpeedShare = 0.3;
			Input.TurnShare = 0.6;
		}
		return;
	}
	switch (Special->Kind)
	{
	case EMoveKind::Brace:
		Input.SpeedShare = 0.0;
		Input.TurnShare = 0.3;
		Input.Firmness = DigsIn;
		break;
	case EMoveKind::Rebuild:
		Input.Firmness = DigsIn;
		break;
	case EMoveKind::Roll:
		// Uncurling, he is still sliding.
		Input.SpeedShare = 0.0;
		Input.TurnShare = 0.3;
		break;
	case EMoveKind::Sidestep:
	case EMoveKind::WallKick:
		// On the ground before and after it she simply runs on.
		Input.Stick = RunIn > Stats.WalkSpeed ? WayTo(State.Yaw) : FVector2D::ZeroVector;
		Input.bSprint = true;
		Input.TurnShare = 0.0;
		break;
	case EMoveKind::Hurl:
		Input.SpeedShare = 0.0;
		Input.TurnShare = Fight.bHolding ? Special->Turn / Stats.TurnRateStanding : 0.0;
		break;
	case EMoveKind::Drag:
		if (Fight.bHolding && Rival.IsValid())
		{
			Input.Stick = GetAim();
			Input.bSprint = true;
			// It is as heavy to turn with as to run with.
			Input.SpeedShare = KaijuRules::DragShare(*Special, CastChecked<AMonsterCharacter>(CharacterOwner)->GetData()->Mass, Rival->GetData()->Mass);
			Input.TurnShare = Input.SpeedShare * 0.6;
		}
		break;
	default:
		break;
	}
}

void UMonsterMovementComponent::ActOnFight(double Dt)
{
	DropFromGrip();
	if (Fight.State == EMonsterState::Staggered)
	{
		LoseGears();
	}
	const FMonsterSpecial* Special = Fight.IsBusy() ? FightStats.Special(Fight.Move) : nullptr;
	if (Fight.bBegins)
	{
		Fight.bBegins = false;
		Crashed.Reset();
		RunIn = FMath::Max(0.0, GetForwardSpeed());
		RunOn = -1.0;
		if (Special && Special->Kind == EMoveKind::WallKick)
		{
			FindWall(*Special);
		}
		else if (Special && Special->Kind == EMoveKind::Rebuild)
		{
			Pile = NearestPile(*Special);
		}
	}
	if (!Special)
	{
		Fight.bGoes = false;
		return;
	}
	if (Special->Kind == EMoveKind::WallKick && bWall && !Fight.bGoes && !Fight.bHolding && Fight.StrikeTime < Special->Strike.WindUp)
	{
		// Up against the wall by the end of the wind-up, from wherever she is.
		const FVector To = WallPoint - UpdatedComponent->GetComponentLocation() / Kaiju::Metre;
		Leap((To / FMath::Max(Special->Strike.WindUp - Fight.StrikeTime, Dt)).GetClampedToMaxSize(FastestApproach));
	}
	if (!Fight.bGoes)
	{
		return;
	}
	Fight.bGoes = false;
	switch (Special->Kind)
	{
	case EMoveKind::Sidestep:
		Hop(*Special);
		break;
	case EMoveKind::WallKick:
		KickOff(*Special);
		break;
	case EMoveKind::Pounce:
		Pounce(*Special);
		break;
	case EMoveKind::Rebuild:
		Rebuild(*Special);
		break;
	case EMoveKind::Roll:
		Velocity = FVector(WayTo(State.Yaw) * FMath::Max(RunIn, Special->Speed[0] * RollStart) * Kaiju::Metre, Velocity.Z);
		break;
	case EMoveKind::Unchained:
		Fight.Unchained = Special->Lasts;
		State.Gear = Stats.TopGear();
		CastChecked<AMonsterCharacter>(CharacterOwner)->SetUltimate(0.0);
		break;
	case EMoveKind::Landslide:
		CastChecked<AMonsterCharacter>(CharacterOwner)->SetUltimate(0.0);
		break;
	default:
		break;
	}
}

void UMonsterMovementComponent::Leap(const FVector& Speed)
{
	// The mode first: leaving the ground can add speed of its own.
	SetMovementMode(MOVE_Falling);
	Velocity = Speed * Kaiju::Metre;
}

void UMonsterMovementComponent::Hop(const FMonsterSpecial& Special)
{
	const FVector2D Ahead = WayTo(State.Yaw);
	const FVector2D Stick(Acceleration);
	const FVector2D Way = Stick.Size() > 0.1 * GetMaxAcceleration() && !bHalted ? Stick.GetSafeNormal() : -Ahead;
	const double Seconds = 2.0 * Special.Push * Kaiju::Metre / FMath::Max(1.0, -GetGravityZ());
	State.SharpTurnFor = 0.0;
	State.SharpTurnRest = FMath::Max(State.SharpTurnRest, Seconds + HopGrace);
	// Hopping back takes the run away; to the side or ahead it carries on.
	RunOn = RunIn * FMath::Clamp(1.0 + (Way | Ahead), 0.0, 1.0);
	Leap(FVector(Ahead * RunOn + Way * FMonsterSpecial::ByGear(Special.Distance, State.Gear) / Seconds, Special.Push));
}

void UMonsterMovementComponent::FindWall(const FMonsterSpecial& Special)
{
	bWall = false;
	Wall.Reset();
	const UMonsterData& Body = *CastChecked<AMonsterCharacter>(CharacterOwner)->GetData();
	const FVector At = UpdatedComponent->GetComponentLocation();
	const FVector Low = At - FVector(0, 0, Body.Height * 0.25 * Kaiju::Metre);
	const double Nose = Body.Front * 0.5;
	TArray<FOverlapResult> Near;
	FCollisionQueryParams Params(SCENE_QUERY_STAT(MonsterWallKick), false, CharacterOwner);
	GetWorld()->OverlapMultiByObjectType(Near, Low, FQuat::Identity, FCollisionObjectQueryParams(ECC_Building), FCollisionShape::MakeSphere((Special.Within + Nose) * Kaiju::Metre), Params);
	double Best = 1e9;
	for (const FOverlapResult& One : Near)
	{
		FVector Point;
		if (!One.GetComponent() || One.GetComponent()->GetClosestPointOnCollision(Low, Point) <= 0.f)
		{
			continue;
		}
		const FVector2D To = FVector2D(Point - Low) / Kaiju::Metre;
		const double Off = KaijuRules::OffFront(State.Yaw, To);
		const double Far = To.Size() - Nose * FMath::Max(0.0, FMath::Cos(FMath::DegreesToRadians(Off)));
		if (Off > WallArc || Far > Special.Within || To.Size() < 0.1 || Far + Off * 0.1 >= Best)
		{
			continue;
		}
		Best = Far + Off * 0.1;
		bWall = true;
		Wall = Cast<ADestructibleBuilding>(One.GetActor());
		WallNormal = -To.GetSafeNormal();
		WallPoint = FVector(FVector2D(Point) / Kaiju::Metre + WallNormal * (Body.Radius + 1.5), At.Z / Kaiju::Metre + KickHeight);
	}
}

void UMonsterMovementComponent::KickOff(const FMonsterSpecial& Special)
{
	const FVector2D Ahead = WayTo(State.Yaw);
	FVector2D Way = GetAim();
	if (bWall)
	{
		const bool bSteers = FVector2D(Acceleration).Size() > 0.1 * GetMaxAcceleration() && !bHalted;
		Way = KaijuRules::KickWay(Ahead, bSteers ? Way : FVector2D::ZeroVector, WallNormal);
		UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
		if (City && Wall.IsValid())
		{
			FBuildingHit Blow;
			Blow.Direction = -WallNormal;
			Blow.Damage = Special.Amount;
			Blow.Push = FMath::Max(RunIn, 20.0);
			Blow.Height = KickHeight;
			City->Hit(*Wall, Blow, false, CastChecked<AMonsterCharacter>(CharacterOwner));
		}
	}
	else
	{
		Way = WayTo(State.Yaw + FMath::Clamp(FMath::FindDeltaAngleDegrees(State.Yaw, YawOf(Way)), -JumpTurn, JumpTurn));
	}
	State.Yaw = YawOf(Way);
	State.YawRate = 0.0;
	Leap(FVector(Way * FMath::Max(RunIn, (double)FMonsterSpecial::ByGear(Special.Speed, State.Gear)), Special.Push));
}

void UMonsterMovementComponent::Pounce(const FMonsterSpecial& Special)
{
	const int32 Gear = FMath::Max(Fight.RunGear, State.Gear);
	const double Far = FMonsterSpecial::ByGear(Special.Distance, Gear);
	const double Speed = FMonsterSpecial::ByGear(Special.Speed, Gear);
	const double Seconds = Far / Speed;
	const FVector2D From = FVector2D(UpdatedComponent->GetComponentLocation()) / Kaiju::Metre;
	double Nearest = Far + Special.Strike.Reach;
	double Yaw = State.Yaw;
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (*It == CharacterOwner || !It->GetData() || It->GetMonsterMovement()->GetFight().bBeaten)
		{
			continue;
		}
		// Where it will be once she gets there.
		FVector2D To = FVector2D(It->GetActorLocation()) / Kaiju::Metre - From;
		const double Distance = To.Size();
		To += FVector2D(It->GetVelocity()) / Kaiju::Metre * FMath::Min(Distance / Speed, Seconds) * 0.6;
		const double Helped = KaijuRules::HelpAim(State.Yaw, To, Special.AimHelp);
		if (Distance < Nearest && Helped != State.Yaw)
		{
			Nearest = Distance;
			Yaw = Helped;
		}
	}
	State.Yaw = Yaw;
	State.YawRate = 0.0;
	Leap(FVector(WayTo(Yaw) * Speed, -GetGravityZ() / Kaiju::Metre * Seconds * 0.5));
}

bool UMonsterMovementComponent::FindStop(const FVector& From, const FVector2D& Way, double Within, FStop& Out) const
{
	const UCapsuleComponent& Capsule = *CharacterOwner->GetCapsuleComponent();
	FCollisionQueryParams Params(SCENE_QUERY_STAT(MonsterGlance), false, CharacterOwner);
	Params.AddIgnoredActors(Capsule.GetMoveIgnoreActors());
	TArray<FHitResult> Hits;
	GetWorld()->SweepMultiByObjectType(Hits, From, From + FVector(Way * Within * Kaiju::Metre, 0.0), FQuat::Identity, FCollisionObjectQueryParams(ECC_Building), Capsule.GetCollisionShape(), Params);
	FVector2D Normals = FVector2D::ZeroVector;
	double First = 0.0;
	for (const FHitResult& Hit : Hits)
	{
		ADestructibleBuilding* Building = Cast<ADestructibleBuilding>(Hit.GetActor());
		const FVector2D Normal = FVector2D(Hit.Normal).GetSafeNormal();
		// By the time she is there she has the speed to go through what can be gone through.
		const double Speed = Hit.Distance > Kaiju::Metre ? Stats.TopSpeed() : Velocity.Size2D() / Kaiju::Metre;
		if ((Way | Normal) > -0.02 || (Building && WadesThrough(*Building, Speed, -(FVector(Way, 0.0) | Hit.ImpactNormal.GetSafeNormal2D()))))
		{
			continue;
		}
		const double Far = Hit.Distance / Kaiju::Metre;
		if (Normals.IsZero())
		{
			Out.Building = Building;
			First = Far;
		}
		// Two corners with a gap between them that is too narrow for her are one wall.
		Normals += Far < First + HeadRoom ? Normal : FVector2D::ZeroVector;
	}
	Out.Normal = Normals.GetSafeNormal();
	Out.In = -(Way | Out.Normal);
	Out.Off = First * Out.In;
	Out.At = From + FVector(Way * FMath::Max(0.0, First - 0.1) * Kaiju::Metre, 0.0);
	return !Normals.IsZero();
}

void UMonsterMovementComponent::GlanceOff()
{
	const FVector2D Swung = Swing;
	Swing = WallBeside = FVector2D::ZeroVector;
	const FVector2D Stick = bHalted ? FVector2D::ZeroVector : FVector2D(Acceleration) / GetMaxAcceleration();
	const double Speed = Velocity.Size2D() / Kaiju::Metre;
	if (Fight.Unchained <= 0.0 || Fight.State != EMonsterState::Free || !IsMovingOnGround() || (Speed < 1.0 && Stick.Size() < 0.1))
	{
		return;
	}
	const FVector From = UpdatedComponent->GetComponentLocation();
	const FVector2D Way = Going();
	const double Quarter = KaijuRules::SwingRoom(Stats, Speed, 1.0) + HeadRoom;
	FStop Stop, Corner, Behind;
	const bool bStop = FindStop(From, Way, Quarter, Stop);
	// She keeps to the side that she began with, or a gap that is too narrow would have her turn left and right in front of it.
	FVector2D Round = KaijuRules::AlongWall(Swung.IsZero() ? Way : Swung, Stick, Stop.Normal);
	const bool bCorner = bStop && FindStop(Stop.At, Round, Quarter, Corner);
	if (bCorner)
	{
		// More or less straight at it both sides are as good, unless one is a corner. A corner that she can't avoid is cut.
		Round = Stop.In > 0.9 && !FindStop(Stop.At, -Round, Quarter, Behind) ? -Round : KaijuRules::AlongWall(Round, Stick, (Stop.Normal + Corner.Normal).GetSafeNormal());
	}
	if (bStop && (bCorner || !Swung.IsZero() || Stop.Off < KaijuRules::SwingRoom(Stats, Speed, Stop.In) + HeadRoom * Stop.In))
	{
		Swing = Round;
		const UMonsterData& Body = *CastChecked<AMonsterCharacter>(CharacterOwner)->GetData();
		if (Stop.Building && Stop.Off + Body.Radius < Body.Front * Stop.In + 1.0 && Speed * Stop.In > KaijuRules::SafeImpactSpeed && !Crashed.Contains(Stop.Building))
		{
			// Her head and shoulder scrape along it before the rest of her has come round.
			Crashed.Add(Stop.Building);
			FMonsterCrash Crash;
			Crash.Building = Stop.Building;
			Crash.Speed = Speed * Stop.In;
			Crash.Direction = Way;
			OnCrash.Broadcast(Crash);
		}
	}
	else if (Stick.Size() > 0.1 && FindStop(From, Stick.GetSafeNormal(), BesideWall * 2.0, Stop) && Stop.Off < BesideWall)
	{
		WallBeside = Stop.Normal;
	}
}

ARubblePile* UMonsterMovementComponent::NearestPile(const FMonsterSpecial& Special) const
{
	const UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	return City ? City->NearestPile(FVector2D(UpdatedComponent->GetComponentLocation()) / Kaiju::Metre, Special.Within) : nullptr;
}

void UMonsterMovementComponent::Rebuild(const FMonsterSpecial& Special)
{
	// The one he reached for when he began, even if he has slid on or was pushed away from it since.
	if (Pile.IsValid())
	{
		CastChecked<AMonsterCharacter>(CharacterOwner)->Heal(Special.Amount);
		GetWorld()->GetSubsystem<UKaijuCitySubsystem>()->UsePile(*Pile);
		Fight.Tell(EMoveNews::Heals);
	}
}

void UMonsterMovementComponent::Catch(AMonsterCharacter& Victim)
{
	const FMonsterSpecial& Special = *FightStats.Special(Fight.Move);
	Fight.Catch(FightStats);
	Rival = &Victim;
	Parting.AddUnique(&Victim);
	UpdatedPrimitive->IgnoreActorWhenMoving(&Victim, true);
	Victim.GetMonsterMovement()->BeHeldBy(*CastChecked<AMonsterCharacter>(CharacterOwner), Special.Grip);
}

void UMonsterMovementComponent::LoseGrip(double Open)
{
	Rival.Reset();
	if (Fight.IsGripping(FightStats))
	{
		Fight.LoseGrip(Open);
	}
}

void UMonsterMovementComponent::BeHeldBy(AMonsterCharacter& NewHolder, double Seconds)
{
	UMonsterMovementComponent& Hands = *NewHolder.GetMonsterMovement();
	Fight.BeHeld(Seconds);
	LoseGears();
	Holder = &NewHolder;
	Crashed.Reset();
	const FVector Apart = (UpdatedComponent->GetComponentLocation() - NewHolder.GetActorLocation()) / Kaiju::Metre;
	HeldFrom = FRotator(0.0, Hands.State.Yaw, 0.0).UnrotateVector(Apart);
	HeldFrom.Z = CastChecked<AMonsterCharacter>(CharacterOwner)->GetFeet().Z / Kaiju::Metre - NewHolder.GetFeet().Z / Kaiju::Metre;
	HeldSide = HeldFrom.Y < 0.0 ? -1.0 : 1.0;
	Parting.AddUnique(&NewHolder);
	UpdatedPrimitive->IgnoreActorWhenMoving(&NewHolder, true);
	// Whoever holds it moves first, so it never trails a frame behind.
	AddTickPrerequisiteComponent(&Hands);
	if (Hands.Fight.Doing(Hands.FightStats, EMoveKind::Hurl))
	{
		SetMovementMode(MOVE_Flying);
	}
}

void UMonsterMovementComponent::BeLetGo()
{
	if (Holder.IsValid())
	{
		RemoveTickPrerequisiteComponent(Holder->GetMonsterMovement());
	}
	Holder.Reset();
	Fight.BeLetGo(FightStats);
	DropFromGrip();
}

void UMonsterMovementComponent::DropFromGrip()
{
	if (IsFlying() && Fight.State != EMonsterState::Held)
	{
		// Whatever ended the grip, nobody stays hanging in the air, or flies on with the swing of it.
		SetMovementMode(MOVE_Falling);
		Velocity = FVector::ZeroVector;
	}
}

FVector UMonsterMovementComponent::HeldAt() const
{
	const UMonsterMovementComponent& Hands = *Holder->GetMonsterMovement();
	const UMonsterData& Me = *CastChecked<AMonsterCharacter>(CharacterOwner)->GetData();
	const UMonsterData& It = *Holder->GetData();
	const FVector Feet = Holder->GetFeet() / Kaiju::Metre + FVector(0, 0, Me.Height * 0.5);
	FVector Place = HeldFrom;
	if (Hands.Fight.Doing(Hands.FightStats, EMoveKind::Drag))
	{
		// Her jaws are in its shoulder, and the rest trails along her side.
		const FVector Beside(It.Front - Me.Height * 0.25, HeldSide * (It.Radius * 0.6 + Me.Radius), 0.0);
		// She runs past it while it falls, instead of pulling it towards her.
		const double Round = FMath::Clamp((HeldFrom.X - Beside.X) / FMath::Max(Hands.GetForwardSpeed(), 25.0), FastestRound, SlowestRound);
		Place = FMath::Lerp(HeldFrom, Beside, Ease(Hands.Fight.HoldTime / Round));
	}
	else if (const FMonsterStrike* Strike = Hands.Fight.Strike(Hands.FightStats))
	{
		const double Share = Hands.Fight.HoldTime / FMath::Max(Strike->Hold, 0.01f);
		const FVector Above(1.0, 0.0, It.Height * 1.12);
		const FVector Ahead(It.Radius + Me.Radius + 8.0, 0.0, It.Height * 0.34);
		Place = FMath::Lerp(HeldFrom, Above, Ease(Share / LiftedBy));
		Place = FMath::Lerp(Place, Ahead, Ease((Share - ThrowsFrom) / (1.0 - ThrowsFrom)));
	}
	return Feet + FRotator(0.0, Hands.State.Yaw, 0.0).RotateVector(Place);
}

double UMonsterMovementComponent::GetTornFrom() const
{
	return Holder.IsValid() ? FVector::Dist2D(HeldAt(), UpdatedComponent->GetComponentLocation() / Kaiju::Metre) : 0.0;
}

double UMonsterMovementComponent::HeldYaw() const
{
	const UMonsterMovementComponent& Hands = *Holder->GetMonsterMovement();
	// Lifted, a long body lies across; dragged, it lies along whoever drags it, on its back or on its face.
	const bool bAcross = CastChecked<AMonsterCharacter>(CharacterOwner)->GetData()->Front > 0.f && Hands.Fight.Doing(Hands.FightStats, EMoveKind::Hurl);
	const double One = Hands.State.Yaw + (bAcross ? 90.0 : 0.0);
	return FMath::Abs(FMath::FindDeltaAngleDegrees(State.Yaw, One)) <= 90.0 ? One : One + 180.0;
}

void UMonsterMovementComponent::LeaveBuildings()
{
	const ADestructibleBuilding* In = nullptr;
	for (const TWeakObjectPtr<ADestructibleBuilding>& One : Inside)
	{
		In = One.IsValid() && HasWalls(*One) ? One.Get() : In;
	}
	if (!In || Fight.State == EMonsterState::Held || Fight.State == EMonsterState::Pinned || Fight.State == EMonsterState::Fallen)
	{
		return;
	}
	const double Speed = Velocity.Size2D() / Kaiju::Metre;
	if (Fight.Unchained > 0.0 && !Fight.IsBusy() && !bHalted && Acceleration.Size2D() > 0.1 * GetMaxAcceleration())
	{
		// No wall holds her, so she may turn round in there and run out again wherever she likes.
		return;
	}
	const bool bPassing = IsThrown() || IsRolling() || IsLeaping() || Fight.Unchained > 0.0 || Speed > RunsOutAlone;
	if (bPassing && Speed > 1.0)
	{
		// What goes in comes out on the other side.
		if (Speed < SlowestInside)
		{
			Velocity.X *= SlowestInside / Speed;
			Velocity.Y *= SlowestInside / Speed;
		}
		return;
	}

	// It stopped in there, against something behind it: out by the nearest side that is open.
	const FFootprint& Print = In->GetFootprint();
	const FVector At = UpdatedComponent->GetComponentLocation();
	const FVector2D Here = Print.ToLocal(FVector2D(At) / Kaiju::Metre);
	const double Clear = CharacterOwner->GetCapsuleComponent()->GetScaledCapsuleRadius() / Kaiju::Metre + 1.5;
	FCollisionQueryParams Params(SCENE_QUERY_STAT(MonsterWayOut), false, CharacterOwner);
	Params.AddIgnoredActors(CharacterOwner->GetCapsuleComponent()->GetMoveIgnoreActors());
	double Best = 1e9;
	FVector2D Out(1.0, 0.0);
	for (const FVector2D& Side : { FVector2D(1, 0), FVector2D(-1, 0), FVector2D(0, 1), FVector2D(0, -1) })
	{
		const double Far = (FMath::Abs(Side.X) > 0.5 ? Print.Half.X : Print.Half.Y) + Clear - (Here | Side);
		const FVector2D Way = Side.GetRotated(Print.Yaw);
		const bool bBlocked = GetWorld()->OverlapAnyTestByObjectType(At + FVector(Way * Far * Kaiju::Metre, 0.0), FQuat::Identity,
			FCollisionObjectQueryParams(ECC_Building), CharacterOwner->GetCapsuleComponent()->GetCollisionShape(), Params);
		const double Cost = Far + (bBlocked ? 1000.0 : 0.0);
		if (Cost < Best)
		{
			Best = Cost;
			Out = Way;
		}
	}
	Velocity.X = Out.X * SlowestInside * Kaiju::Metre;
	Velocity.Y = Out.Y * SlowestInside * Kaiju::Metre;
}

void UMonsterMovementComponent::LieClear(double Dt)
{
	UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	const FVector2D Drift = FVector2D(Velocity) / Kaiju::Metre;
	const bool bFast = Drift.Size() > KaijuRules::SafeImpactSpeed;
	if (!City || !Fight.IsDown() || (bFast && !IsThrown()))
	{
		LieTurn = LieSpin = LieSlide = 0.0;
		return;
	}
	AMonsterCharacter& Monster = *CastChecked<AMonsterCharacter>(CharacterOwner);
	const bool bHelpless = Fight.State == EMonsterState::Pinned || Fight.State == EMonsterState::Fallen;
	FLyingBody Lying = Monster.GetLying();
	if (!bHelpless || !IsMovingOnGround())
	{
		// They fly far out, and are back at its sides before it is up again.
		Lying.Arms.Empty();
	}
	TArray<FLyingWall> Walls;
	for (ADestructibleBuilding* Building : City->GetBuildings())
	{
		// One that it is flying through lets it out by itself.
		if (!Building || !HasWalls(*Building) || Building->GetFootprint().Distance(Lying.Middle) > LyingReach + Drift.Size() * FlightLooks || (!bHelpless && Inside.Contains(Building))
			|| (bFast && KaijuRules::GoesThrough(City->ToughnessOf(*Building), Drift.Size())))
		{
			continue;
		}
		const FLyingWall Beside { Building->GetFootprint(), Building->GetGround() + (Building->IsStanding() ? Building->GetHeight() : Building->GetCut()) };
		if (!bFast && Building->GetClassOf() == EBuildingClass::Weak && Fight.State != EMonsterState::GettingUp && KaijuRules::DeepIn(Lying, MakeArrayView(&Beside, 1)) > Lying.Flesh + Crushes)
		{
			FBuildingHit Blow;
			Blow.Direction = KaijuRules::WayOf(Building->GetFootprint().Center - Lying.Middle);
			Blow.Height = Building->GetHeight() * 0.5;
			City->Hit(*Building, Blow, true, &Monster);
			continue;
		}
		Walls.Add(Beside);
	}

	if (bFast)
	{
		// It can't stop, but it can lie along the wall by the time it gets there.
		for (double Time = 0.0; Time < FlightLooks; Time += 0.05)
		{
			const FVector2D Then = Lying.Middle + Drift * Time;
			if (Walls.ContainsByPredicate([&](const FLyingWall& One) { return One.Print.Distance(Then) < Monster.GetData()->Radius; }))
			{
				for (FVector& Place : Lying.Trunk) { Place += FVector(Drift * Time, 0.0); }
				Lying.Middle = Then;
				break;
			}
		}
	}
	LieTurn = KaijuRules::TurnOutOf(Lying, Walls, LieTurn, bFast);
	const FVector2D Out = bFast ? FVector2D::ZeroVector : KaijuRules::SlideOutOf(Lying, Walls, LieTurn);
	if (const double Slide = SlidesOut.Step(Out.Size(), LieSlide, Dt); Slide > 0.0)
	{
		PushOut(Out.GetSafeNormal() * Slide);
	}
	if (const double Turn = (bFast ? Tumbles : ComesRound).Step(FMath::Abs(LieTurn), LieSpin, Dt) * FMath::Sign(LieTurn); Turn != 0.0)
	{
		SetHeading(State.Yaw + Turn);
		LieTurn -= Turn;
	}
}

void UMonsterMovementComponent::RollOver(double Dt)
{
	const double Askew = CastChecked<AMonsterCharacter>(CharacterOwner)->GetBody()->GetMotion().GetAskew();
	if (const double Turn = RollsOver.Step(FMath::Abs(Askew), RollSpeed, Dt) * FMath::Sign(Askew); Turn != 0.0)
	{
		SetHeading(State.Yaw + Turn);
		Rolled += Turn;
	}
}

FVector2D UMonsterMovementComponent::Topples() const
{
	const AMonsterCharacter& Monster = *CastChecked<AMonsterCharacter>(CharacterOwner);
	const FVector2D Ahead = WayTo(State.Yaw);
	if (Monster.GetData()->Body.DownTilt < Monster.GetData()->Body.FallenTilt)
	{
		// Four legs give way to the side, and the pose lies on her right one.
		return FVector2D(-Ahead.Y, Ahead.X);
	}
	const TArray<FQuat>& Turns = Monster.GetBody()->GetMotion().GetStance().Turns;
	if ((Fight.IsDown() || Fight.State == EMonsterState::Held) && !Turns.IsEmpty() && Turns[0].GetUpVector().Z < 0.95)
	{
		return FVector2D::ZeroVector;
	}
	// On his back, unless the blow came from behind.
	for (TActorIterator<AMonsterCharacter> It(GetWorld()); It; ++It)
	{
		if (*It != CharacterOwner && (FVector2D(It->GetActorLocation() - UpdatedComponent->GetComponentLocation()).GetSafeNormal() | Ahead) < -0.5)
		{
			return Ahead;
		}
	}
	return -Ahead;
}

void UMonsterMovementComponent::PartFromMonsters()
{
	for (int32 I = Parting.Num() - 1; I >= 0; --I)
	{
		AMonsterCharacter* Other = Parting[I].Get();
		if (Other && (Other == Rival || Other == Holder))
		{
			continue;
		}
		const double Touching = Other ? Other->GetData()->Radius + CastChecked<AMonsterCharacter>(CharacterOwner)->GetData()->Radius + 0.5 : 0.0;
		if (Other && FVector::Dist2D(Other->GetActorLocation(), UpdatedComponent->GetComponentLocation()) < Touching * Kaiju::Metre)
		{
			continue;
		}
		if (Other)
		{
			UpdatedPrimitive->IgnoreActorWhenMoving(Other, false);
		}
		Parting.RemoveAtSwap(I);
	}
}
