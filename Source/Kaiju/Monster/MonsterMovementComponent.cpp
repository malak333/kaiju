#include "Monster/MonsterMovementComponent.h"
#include "Components/CapsuleComponent.h"
#include "Engine/World.h"
#include "GameFramework/Character.h"
#include "KaijuUnits.h"
#include "Monster/MonsterData.h"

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
	Input.Stick = FVector2D(Acceleration) / GetMaxAcceleration() * (Strike ? Strike->Steering : 1.f);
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
		Super::PerformMovement(Step / Parts);
	}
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
	if (Fight.State == EMonsterState::Launched && !IsWalkable(Hit) && Hit.GetComponent() && !Crashed.Contains(Hit.GetComponent()))
	{
		Crashed.Add(Hit.GetComponent());
		OnCrash.Broadcast(Hit.GetComponent(), FMath::Max(0.0, -(Velocity | Hit.ImpactNormal)) / Kaiju::Metre);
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

void UMonsterMovementComponent::Press(EStrikeClass Class)
{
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
