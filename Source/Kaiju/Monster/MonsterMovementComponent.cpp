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

	const bool bOwnFeet = Fight.State == EMonsterState::Free || Fight.State == EMonsterState::Attacking;
	if (!bOwnFeet)
	{
		const double Brake = Fight.State == EMonsterState::Shoved ? FightStats.ShoveBrake
			: Fight.State == EMonsterState::Flinching ? Stats.Braking() : FightStats.SlideBrake;
		Velocity = Velocity.GetSafeNormal2D() * FMath::Max(0.0, Velocity.Size2D() - Brake * Kaiju::Metre * DeltaTime);
		return;
	}

	const FMonsterStrike* Strike = Fight.Strike(FightStats);
	FMonsterMoveInput Input;
	Input.Stick = bHalted ? FVector2D::ZeroVector : FVector2D(Acceleration) / GetMaxAcceleration() * (Strike ? Strike->Steering : 1.f);
	Input.bSprint = bSprint;
	Input.bOnRubble = IsOnRubble();

	// The engine may have changed the velocity since the last step, for example against a wall.
	State.Velocity = FVector2D(Velocity) / Kaiju::Metre;
	KaijuRules::StepMove(State, Stats, Input, DeltaTime);
	Velocity = FVector(State.Velocity * Kaiju::Metre, 0.0);

	const bool bLunging = Strike && Fight.StrikeTime >= Strike->WindUp && Fight.StrikeTime < Strike->WindUp + Strike->Active;
	if (bLunging && Fight.Struck.IsEmpty() && GetForwardSpeed() < Strike->LungeSpeed)
	{
		Velocity = FRotator(0.0, State.Yaw, 0.0).Vector() * Strike->LungeSpeed * Kaiju::Metre;
	}
}

void UMonsterMovementComponent::PhysicsRotation(float DeltaTime)
{
	if (HasValidData() && IsMovingOnGround())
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
		Fight.bTouchedDown |= Fight.State == EMonsterState::Launched && IsMovingOnGround();
		Fight.Advance(FightStats, Velocity.Size2D() / Kaiju::Metre, State.Gear, IsMovingOnGround(), Step / Parts);
		BreakThrough(Step / Parts);
		Super::PerformMovement(Step / Parts);
		if (bStoppedDead)
		{
			Velocity.X = Velocity.Y = 0.0;
			bStoppedDead = false;
		}
	}
	StopIgnoringLeftBuildings();
}

void UMonsterMovementComponent::BreakThrough(double Dt)
{
	const bool bThrown = IsThrown();
	const bool bOwnFeet = Fight.State == EMonsterState::Free || Fight.State == EMonsterState::Attacking;
	const FVector Way = Velocity.GetSafeNormal2D();
	UKaijuCitySubsystem* City = GetWorld()->GetSubsystem<UKaijuCitySubsystem>();
	if (!City || (!bThrown && !bOwnFeet) || Way.IsZero())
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
		FMonsterCrash Crash;
		Crash.Building = Building;
		Crash.Speed = Velocity.Size2D() / Kaiju::Metre * FMath::Clamp(-(Way | Hit.ImpactNormal.GetSafeNormal2D()), 0.0, 1.0);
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
			// Nothing small stops them.
			Crash.bThrough = Building->GetClassOf() == EBuildingClass::Weak && Crash.Speed >= City->GetData().WadeSpeed;
			Loss *= City->GetData().WadeLoss / FMath::Sqrt(CastChecked<AMonsterCharacter>(CharacterOwner)->GetData()->Mass);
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
	State.Gear = 0;
	State.GearFill = 0.0;
	Velocity = FVector(Way * 2.0, FMath::Min(0.0, Velocity.Z / Kaiju::Metre)) * Kaiju::Metre;
	return true;
}

void UMonsterMovementComponent::StopMovementImmediately()
{
	if (!IsThrown())
	{
		Super::StopMovementImmediately();
	}
}

void UMonsterMovementComponent::SetDefaultMovementMode()
{
	if (!IsThrown())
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
	Super::ProcessLanded(Hit, RemainingTime, Iterations);
}

void UMonsterMovementComponent::HandleImpact(const FHitResult& Hit, float TimeSlice, const FVector& MoveDelta)
{
	// Called while Velocity is still what it was before the wall.
	ADestructibleBuilding* Building = Cast<ADestructibleBuilding>(Hit.GetActor());
	UObject* Thing = Building ? (UObject*)Building : Hit.GetComponent();
	if (Fight.State == EMonsterState::Launched && !IsWalkable(Hit) && Thing && !Crashed.Contains(Thing))
	{
		Crashed.Add(Thing);
		FMonsterCrash Crash;
		Crash.Building = Building;
		Crash.Speed = FMath::Max(0.0, -(Velocity | Hit.ImpactNormal)) / Kaiju::Metre;
		Crash.Direction = FVector2D(Velocity.GetSafeNormal2D());
		Crash.bThrown = true;
		bStoppedDead = Building && Crash.Speed > KaijuRules::SafeImpactSpeed;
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
	Fight.Fall();
	State.Gear = 0;
	State.GearFill = 0.0;
	Velocity = FVector(0.0, 0.0, Velocity.Z);
}

void UMonsterMovementComponent::PressMove(EMonsterMove Move)
{
	if (Move == EMonsterMove::Light || Move == EMonsterMove::Heavy)
	{
		Press(Move == EMonsterMove::Light ? EStrikeClass::Light : EStrikeClass::Heavy);
	}
}

void UMonsterMovementComponent::ReleaseMove(EMonsterMove Move)
{
}

void UMonsterMovementComponent::Press(EStrikeClass Class)
{
	if (bHalted)
	{
		return;
	}
	Fight.Press(Class, FMath::Max(0.0, GetForwardSpeed()), State.Gear);
}

bool UMonsterMovementComponent::MarkStruck(uint32 Id)
{
	const int32 Before = Fight.Struck.Num();
	Fight.Struck.AddUnique(Id);
	return Fight.Struck.Num() > Before;
}

void UMonsterMovementComponent::TakeHit(const FStrikeOutcome& Outcome)
{
	Fight.TakeHit(FightStats, Outcome);
	if (Outcome.bDropsGears)
	{
		State.Gear = 0;
		State.GearFill = 0.0;
	}
	if (Outcome.Reaction == EHitReaction::Launch)
	{
		// The mode first: leaving the ground can add speed of its own.
		Crashed.Reset();
		SetMovementMode(MOVE_Falling);
	}
	if (Outcome.Reaction == EHitReaction::Launch || Outcome.Reaction == EHitReaction::Shove)
	{
		Velocity = Outcome.Velocity * Kaiju::Metre;
	}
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
