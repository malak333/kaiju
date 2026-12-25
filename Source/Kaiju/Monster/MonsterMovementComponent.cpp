#include "Monster/MonsterMovementComponent.h"
#include "City/CityData.h"
#include "City/DestructibleBuilding.h"
#include "City/KaijuCitySubsystem.h"
#include "Components/CapsuleComponent.h"
#include "Engine/World.h"
#include "GameFramework/Character.h"
#include "KaijuUnits.h"
#include "Monster/MonsterCharacter.h"
#include "Monster/MonsterData.h"
#include "Rules/HitRules.h"

namespace
{
	/** m/s, for a body in someone's hands, and for one that jaws drag along: that much weight trails behind instead of whipping round */
	constexpr double FastestSwing = 220.0;
	constexpr double FastestTow = 60.0;
	/** Degrees per second that a body comes round in a grip, and in its own leap */
	constexpr double SwingTurn = 300.0;
	constexpr double LeapTurn = 900.0;
}

UMonsterMovementComponent::UMonsterMovementComponent()
{
	// Only scales the stick on its way in; StepMove decides the real acceleration.
	MaxAcceleration = 2000.f;
	bOrientRotationToMovement = false;
	bUseControllerDesiredRotation = false;

	// Nothing steers or slows a monster in the air.
	AirControl = 0.f;
	AirControlBoostMultiplier = 0.f;
	FallingLateralFriction = 0.f;
	BrakingDecelerationFalling = 0.f;

	MaxSimulationTimeStep = 1.f / 30.f;
	MaxSimulationIterations = 8;
	MaxDepenetrationWithGeometry = 3000.f;
	MaxDepenetrationWithPawn = 1000.f;
	bEnablePhysicsInteraction = false;

	// The second monster stands in the world without a player.
	bRunPhysicsWithNoController = true;
}

void UMonsterMovementComponent::ApplyData(const UMonsterData& Data)
{
	Stats = Data.Move;
	FightStats = Data.Fight;
	GravityScale = Data.Gravity;
	MaxStepHeight = Data.StepHeight * Kaiju::Metre;
	SetWalkableFloorAngle(45.f);
}

void UMonsterMovementComponent::SetHeading(double Yaw)
{
	State.Yaw = FRotator::NormalizeAxis(Yaw);
	State.YawRate = 0.0;
	if (UpdatedComponent)
	{
		MoveUpdatedComponent(FVector::ZeroVector, FRotator(0.0, State.Yaw, 0.0), false);
	}
}

float UMonsterMovementComponent::GetMaxSpeed() const
{
	return (bSprint ? Stats.GearSpeeds[State.Gear] : Stats.WalkSpeed) * Kaiju::Metre;
}

void UMonsterMovementComponent::CalcVelocity(float DeltaTime, float Friction, bool bFluid, float BrakingDeceleration)
{
	if (Fight.State == EMonsterState::Held && Holder.IsValid())
	{
		// Wherever the hands go, but never faster than a body can be swung. The hands are there already, after a whole frame, and it
		// takes as long, or it would hit a wall twice as hard whenever a long frame comes in two parts.
		const FVector To = (HeldAt() - UpdatedComponent->GetComponentLocation() / Kaiju::Metre) / FMath::Max3((double)DeltaTime, (double)MIN_TICK_TIME, FrameLeft);
		const FVector Swung = (IsFalling() ? FVector(To.X, To.Y, 0.0) : To).GetClampedToMaxSize(IsDragged() ? FastestTow : FastestSwing) * Kaiju::Metre;
		Velocity = IsFlying() ? Swung : FVector(Swung.X, Swung.Y, 0.0);
		return;
	}
	// Off the ground the gears hold: flying fast after a hit is not running.
	if (!IsMovingOnGround())
	{
		Super::CalcVelocity(DeltaTime, Friction, bFluid, BrakingDeceleration);
		return;
	}
	if (!HasValidData() || DeltaTime < MIN_TICK_TIME)
	{
		return;
	}

	if (!Fight.IsOnOwnFeet())
	{
		// A skid ends a moment before it can move again, however fast it began.
		const double Skid = Velocity.Size2D() / Kaiju::Metre / FMath::Max(Fight.StateTime - 0.25, (double)DeltaTime);
		const double Brake = Fight.State == EMonsterState::Shoved ? FightStats.ShoveBrake
			: Fight.State == EMonsterState::Staggered ? FMath::Max(Skid, (double)FightStats.ShoveBrake)
			: Fight.State == EMonsterState::Flinching ? Stats.Braking() : FightStats.SlideBrake;
		Velocity = Velocity.GetSafeNormal2D() * FMath::Max(0.0, Velocity.Size2D() - Brake * Kaiju::Metre * DeltaTime);
		return;
	}

	const FMonsterStrike* Strike = Fight.Strike(FightStats);
	FMonsterMoveInput Input;
	Input.Stick = bHalted ? FVector2D::ZeroVector : FVector2D(Acceleration) / GetMaxAcceleration() * (Strike ? Strike->Steering : 1.f);
	Input.bSprint = bSprint;
	Input.bOnRubble = IsOnRubble();
	Input.bUnchained = Fight.Unchained > 0.0;
	LimitInput(Input);

	// The engine may have changed the velocity since the last step, for example against a wall.
	State.Velocity = FVector2D(Velocity) / Kaiju::Metre;
	if (const FMonsterSpecial* Roll = IsRolling() ? Fight.Doing(FightStats, EMoveKind::Roll) : nullptr)
	{
		KaijuRules::StepRoll(State, Input.Stick, Roll->Speed[0], Roll->Push, Roll->Turn, DeltaTime);
	}
	else
	{
		KaijuRules::StepMove(State, Stats, Input, DeltaTime);
	}
	Velocity = FVector(State.Velocity * Kaiju::Metre, 0.0);

	const bool bLunging = Strike && Strike->LungeSpeed > 0.f && Fight.StrikeTime >= Strike->WindUp && Fight.StrikeTime < Strike->WindUp + Strike->Active;
	if (bLunging && Fight.Struck.IsEmpty() && GetForwardSpeed() < Strike->LungeSpeed)
	{
		Velocity = FRotator(0.0, State.Yaw, 0.0).Vector() * Strike->LungeSpeed * Kaiju::Metre;
	}
}

void UMonsterMovementComponent::PhysicsRotation(float DeltaTime)
{
	const bool bSwung = Fight.State == EMonsterState::Held;
	if (HasValidData() && (bSwung || IsLeaping()))
	{
		// In the air the body comes round to where it is going instead of snapping there.
		const double Now = UpdatedComponent->GetComponentRotation().Yaw;
		const double Goal = bSwung && Holder.IsValid() ? HeldYaw() : State.Yaw;
		const double Most = (bSwung ? SwingTurn : LeapTurn) * DeltaTime;
		const double Turned = FRotator::NormalizeAxis(Now + FMath::Clamp(FMath::FindDeltaAngleDegrees(Now, Goal), -Most, Most));
		MoveUpdatedComponent(FVector::ZeroVector, FRotator(0.0, Turned, 0.0), false);
		State.Yaw = bSwung ? Turned : State.Yaw;
	}
	else if (HasValidData() && IsMovingOnGround())
	{
		MoveUpdatedComponent(FVector::ZeroVector, FRotator(0.0, State.Yaw, 0.0), false);
	}
}

void UMonsterMovementComponent::PerformMovement(float DeltaTime)
{
	const double Step = Fight.SpendPause(DeltaTime);
	if (Step < MIN_TICK_TIME)
	{
		return;
	}
	// The engine drops the rest of a long frame when a monster only turns on the spot, so it gets the frame in short parts.
	Lived += Step;
	const int32 Parts = FMath::CeilToInt(Step / (MaxSimulationTimeStep * 0.99));
	for (int32 I = 0; I < Parts; ++I)
	{
		FrameLeft = Step * (Parts - I) / Parts;
		Fight.bTouchedDown |= Fight.State == EMonsterState::Launched && IsMovingOnGround();
		Fight.Advance(FightStats, Sense(), Step / Parts);
		ActOnFight(Step / Parts);
		BreakThrough(Step / Parts);
		GlanceOff();
		LeaveBuildings();
		Super::PerformMovement(Step / Parts);
		if (bStoppedDead)
		{
			Velocity.X = Velocity.Y = 0.0;
			bStoppedDead = false;
		}
	}
	LieClear(Step);
	RollOver(Step);
	StopIgnoringLeftBuildings();
	PartFromMonsters();
	TellNews();
}

void UMonsterMovementComponent::BreakThrough(double Dt)
{
	const bool bThrown = IsThrown() || IsDragged();
	const FVector Way = Velocity.GetSafeNormal2D();
	UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	// On its way to a wall to kick off, it wants that wall to stand.
	const bool bKicksOff = Fight.Doing(FightStats, EMoveKind::WallKick) && !Fight.bHolding;
	if (!City || (!bThrown && !Fight.IsOnOwnFeet()) || bKicksOff || Way.IsZero())
	{
		return;
	}
	const UCapsuleComponent& Capsule = *CharacterOwner->GetCapsuleComponent();
	FCollisionQueryParams Params(SCENE_QUERY_STAT(MonsterBreakThrough), false, CharacterOwner);
	Params.AddIgnoredActors(Capsule.GetMoveIgnoreActors());
	const FVector From = UpdatedComponent->GetComponentLocation();
	const FVector To = From + FVector(Velocity.X, Velocity.Y, FMath::Max(0.0, Velocity.Z)) * Dt + Way * 0.2 * Kaiju::Metre;
	TArray<FHitResult> Hits;
	GetWorld()->SweepMultiByObjectType(Hits, From, To, FQuat::Identity, FCollisionObjectQueryParams(ECC_Building), Capsule.GetCollisionShape(), Params);
	for (const FHitResult& Hit : Hits)
	{
		ADestructibleBuilding* Building = Cast<ADestructibleBuilding>(Hit.GetActor());
		if (!Building || Inside.Contains(Building))
		{
			continue;
		}
		const FBuildingToughness& Toughness = City->ToughnessOf(*Building);
		const double Speed = Velocity.Size2D() / Kaiju::Metre, In = FMath::Clamp(-(Way | Hit.ImpactNormal.GetSafeNormal2D()), 0.0, 1.0);
		FMonsterCrash Crash;
		Crash.Building = Building;
		Crash.Thing = Building;
		Crash.Speed = Speed * In;
		Crash.Direction = FVector2D(Way);
		Crash.bThrown = bThrown;
		Crash.bThrough = true;
		double Loss = Toughness.SpeedLoss;
		if (bThrown)
		{
			Crash.bThrough = KaijuRules::GoesThrough(Toughness, Crash.Speed);
		}
		else
		{
			Crash.bThrough = WadesThrough(*Building, Speed, In);
			Loss *= City->GetData().WadeLoss / FMath::Sqrt(CastChecked<AMonsterCharacter>(CharacterOwner)->GetData()->Mass);
			Loss = FMath::Min(Loss, Speed * 0.5);
		}
		if (!Crash.bThrough)
		{
			// The engine stops it at the wall, and HandleImpact tells everyone.
			continue;
		}
		Inside.Add(Building);
		UpdatedPrimitive->IgnoreActorWhenMoving(Building, true);
		OnCrash.Broadcast(Crash);
		const double Left = FMath::Max(0.0, Velocity.Size2D() - Loss * Kaiju::Metre);
		Velocity.X = Way.X * Left;
		Velocity.Y = Way.Y * Left;
	}
}

bool UMonsterMovementComponent::WadesThrough(const ADestructibleBuilding& Building, double Speed, double In) const
{
	const UKaijuCitySubsystem& City = *GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (Building.GetClassOf() == EBuildingClass::Weak || Speed * In < City.GetData().WadeSpeed)
	{
		// Nothing small stops them.
		return Speed * In >= City.GetData().WadeSpeed;
	}
	// The bigger ones only give way to a boulder at speed, and to a wolf unchained, who has the force of her last gear from the first step.
	const double Drive = Fight.Unchained > 0.0 ? Stats.TopSpeed() : IsRolling() ? Speed : 0.0;
	return KaijuRules::GoesThrough(City.ToughnessOf(Building), Drive * In);
}

void UMonsterMovementComponent::StopIgnoringLeftBuildings()
{
	for (int32 I = Inside.Num() - 1; I >= 0; --I)
	{
		ADestructibleBuilding* Building = Inside[I].Get();
		const UCapsuleComponent* Capsule = CharacterOwner ? CharacterOwner->GetCapsuleComponent() : nullptr;
		if (Building && Capsule && Building->GetFootprint().Distance(FVector2D(UpdatedComponent->GetComponentLocation()) / Kaiju::Metre) < Capsule->GetScaledCapsuleRadius() / Kaiju::Metre + 1.0)
		{
			continue;
		}
		if (Building && UpdatedPrimitive)
		{
			UpdatedPrimitive->IgnoreActorWhenMoving(Building, false);
		}
		Inside.RemoveAtSwap(I);
	}
}

bool UMonsterMovementComponent::Pin(const FVector2D& Way)
{
	if (!Fight.Pin(FightStats))
	{
		return false;
	}
	LoseGears();
	Velocity = FVector(Way * 2.0, FMath::Min(0.0, Velocity.Z / Kaiju::Metre)) * Kaiju::Metre;
	return true;
}

void UMonsterMovementComponent::StopMovementImmediately()
{
	if (!IsSwept())
	{
		Super::StopMovementImmediately();
	}
}

void UMonsterMovementComponent::SetDefaultMovementMode()
{
	if (!IsSwept())
	{
		Super::SetDefaultMovementMode();
	}
}

void UMonsterMovementComponent::ProcessLanded(const FHitResult& Hit, float RemainingTime, int32 Iterations)
{
	if (Fight.State == EMonsterState::Launched && !Fight.bTouchedDown)
	{
		Fight.bTouchedDown = true;
		Velocity.X *= FightStats.TouchdownKeep;
		Velocity.Y *= FightStats.TouchdownKeep;
	}
	else if (RunOn >= 0.0 && Fight.Doing(FightStats, EMoveKind::Sidestep))
	{
		// Straight back into the run it hopped out of
		Velocity = FRotator(0.0, State.Yaw, 0.0).Vector() * RunOn * Kaiju::Metre;
	}
	RunOn = -1.0;
	ADestructibleBuilding* Roof = Cast<ADestructibleBuilding>(Hit.GetActor());
	UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (Roof && City && Roof->GetClassOf() == EBuildingClass::Weak)
	{
		// No roof of a small house carries a giant.
		FBuildingHit Blow;
		Blow.Direction = GetAim();
		Blow.Height = Roof->GetHeight();
		City->Hit(*Roof, Blow, true, CastChecked<AMonsterCharacter>(CharacterOwner));
	}
	Super::ProcessLanded(Hit, RemainingTime, Iterations);
}

void UMonsterMovementComponent::HandleImpact(const FHitResult& Hit, float TimeSlice, const FVector& MoveDelta)
{
	// Called while Velocity is still what it was before the wall.
	ADestructibleBuilding* Building = Cast<ADestructibleBuilding>(Hit.GetActor());
	UObject* Thing = Building ? (UObject*)Building : Hit.GetComponent();
	const bool bCharges = (IsRolling() || (IsLeaping() && Fight.Doing(FightStats, EMoveKind::Pounce))) && !Cast<AMonsterCharacter>(Hit.GetActor());
	// The end of the arena out at sea stops everybody, but nobody crashes into what can't be seen.
	const bool bSeen = Hit.GetActor() && !Hit.GetActor()->IsHidden();
	if ((Fight.State == EMonsterState::Launched || IsDragged() || bCharges) && !IsWalkable(Hit) && Thing && bSeen && !Crashed.Contains(Thing))
	{
		Crashed.Add(Thing);
		FMonsterCrash Crash;
		Crash.Building = Building;
		Crash.Thing = Hit.GetActor();
		Crash.Speed = FMath::Max(0.0, -(Velocity | Hit.ImpactNormal)) / Kaiju::Metre;
		Crash.Direction = FVector2D(Velocity.GetSafeNormal2D());
		// Only a boulder is harder than a wall.
		Crash.bThrown = !IsRolling();
		const bool bHard = Crash.Speed > KaijuRules::SafeImpactSpeed;
		bStoppedDead = Building && bHard;
		if (bCharges && bHard)
		{
			const FMonsterSpecial& Special = *FightStats.Special(Fight.Move);
			bStoppedDead = true;
			Fight.Tell(EMoveNews::Misses);
			Fight.Stagger(Special.OpenTime);
			LoseGears();
		}
		if (IsDragged() && bHard)
		{
			Holder->GetMonsterMovement()->Fight.EndHold();
		}
		OnCrash.Broadcast(Crash);
	}
	Super::HandleImpact(Hit, TimeSlice, MoveDelta);
}

void UMonsterMovementComponent::PushOut(const FVector2D& Out)
{
	const FVector Way(Out.GetSafeNormal(), 0.0);
	FHitResult Hit;
	SafeMoveUpdatedComponent(FVector(Out, 0.0) * Kaiju::Metre, UpdatedComponent->GetComponentQuat(), true, Hit);
	Velocity -= Way * FMath::Min(0.0, Velocity | Way);
}

double UMonsterMovementComponent::GetForwardSpeed() const
{
	return (Velocity | FRotator(0.0, State.Yaw, 0.0).Vector()) / Kaiju::Metre;
}

void UMonsterMovementComponent::Fall()
{
	// The last step it takes is how its body knows where to go over.
	const FVector2D Way = Topples() * 2.0 * Kaiju::Metre;
	if (Fight.State != EMonsterState::Launched)
	{
		Crashed.Reset();
	}
	Fight.Fall(IsMovingOnGround());
	DropFromGrip();
	LoseGears();
	if (Fight.State == EMonsterState::Fallen)
	{
		Velocity = FVector(Way, 0.0);
	}
}

void UMonsterMovementComponent::LoseGears()
{
	if (Fight.Unchained <= 0.0)
	{
		State.Gear = 0;
		State.GearFill = 0.0;
	}
}

void UMonsterMovementComponent::PressMove(EMonsterMove Move)
{
	if (!bHalted)
	{
		Fight.Press(FightStats, Move, Sense());
		TellNews();
	}
}

void UMonsterMovementComponent::ReleaseMove(EMonsterMove Move)
{
	Fight.Release(Move);
}

void UMonsterMovementComponent::Press(EStrikeClass Class)
{
	const EMonsterMove Move = Class == EStrikeClass::Light ? EMonsterMove::Light : EMonsterMove::Heavy;
	PressMove(Move);
	ReleaseMove(Move);
}

void UMonsterMovementComponent::SetHalted(bool bInHalted)
{
	if (bInHalted)
	{
		const bool bInAir = IsLeaping();
		Fight.Halt();
		DropFromGrip();
		if (bInAir)
		{
			Velocity.X = Velocity.Y = 0.0;
		}
	}
	bHalted = bInHalted;
}

void UMonsterMovementComponent::Finish()
{
	ReleaseAll();
	bHalted = true;
}

bool UMonsterMovementComponent::MarkStruck(uint32 Id)
{
	const int32 Before = Fight.Struck.Num();
	Fight.Struck.AddUnique(Id);
	return Fight.Struck.Num() > Before;
}

void UMonsterMovementComponent::TakeHit(const FStrikeOutcome& Outcome)
{
	if (Outcome.bDodged)
	{
		Fight.Tell(EMoveNews::Dodges);
		return;
	}
	Fight.TakeHit(FightStats, Outcome);
	if (Outcome.bDropsGears)
	{
		LoseGears();
	}
	if (Outcome.Reaction == EHitReaction::Launch)
	{
		// The mode first: leaving the ground can add speed of its own.
		Crashed.Reset();
		SetMovementMode(MOVE_Falling);
	}
	if (Outcome.Reaction == EHitReaction::Pin)
	{
		// Down where it stands, sliding a little.
		const FVector2D Slide = FVector2D(Outcome.Velocity).GetSafeNormal() * 2.0 * Kaiju::Metre;
		Velocity = FVector(Slide, FMath::Min(0.0, Velocity.Z));
	}
	else if (Outcome.Reaction != EHitReaction::None && Outcome.Reaction != EHitReaction::Flinch)
	{
		Velocity = Outcome.Velocity * Kaiju::Metre;
	}
}

void UMonsterMovementComponent::Rebound(double Seconds, const FVector& Speed)
{
	Fight.Stagger(Seconds);
	LoseGears();
	Velocity = Speed * Kaiju::Metre;
}

bool UMonsterMovementComponent::IsOnRubble() const
{
	const UCapsuleComponent* Capsule = CharacterOwner ? CharacterOwner->GetCapsuleComponent() : nullptr;
	if (!Capsule || !GetWorld())
	{
		return false;
	}
	const FVector Feet = UpdatedComponent->GetComponentLocation() - FVector(0, 0, Capsule->GetScaledCapsuleHalfHeight());
	FCollisionQueryParams Params(SCENE_QUERY_STAT(MonsterRubble), false, CharacterOwner);
	return GetWorld()->OverlapAnyTestByObjectType(Feet, FQuat::Identity, FCollisionObjectQueryParams(ECC_Rubble),
		FCollisionShape::MakeSphere(Capsule->GetScaledCapsuleRadius() * 0.7f), Params);
}
