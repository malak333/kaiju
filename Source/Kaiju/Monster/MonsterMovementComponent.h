#pragma once

#include "GameFramework/CharacterMovementComponent.h"
#include "Rules/FightRules.h"
#include "Rules/MoveRules.h"
#include "MonsterMovementComponent.generated.h"

class UMonsterData;

class ADestructibleBuilding;

/** A monster ran or was thrown into something solid. */
struct FMonsterCrash
{
	/** Null for anything that can't break */
	ADestructibleBuilding* Building = nullptr;
	/** m/s, straight into what it hit, and which way it was going */
	double Speed = 0.0;
	FVector2D Direction = FVector2D(1.0, 0.0);
	/** Not on its own feet, so it hurts */
	bool bThrown = false;
	/** It comes out on the other side. */
	bool bThrough = false;
};
DECLARE_MULTICAST_DELEGATE_OneParam(FMonsterCrashed, const FMonsterCrash&);

/**
 * Unreal's character movement, with KaijuRules::StepMove deciding speed and heading on the ground and FMonsterFight deciding
 * when the monster may move at all. Both run on the same clock, and a hit pause stops that clock for this monster only.
 */
UCLASS()
class KAIJU_API UMonsterMovementComponent : public UCharacterMovementComponent
{
	GENERATED_BODY()

public:
	UMonsterMovementComponent();

	void ApplyData(const UMonsterData& Data);
	void SetSprint(bool bInSprint) { bSprint = bInSprint; }
	/** The only way to turn a monster from outside the rules. */
	void SetHeading(double Yaw);

	const FMonsterMoveState& GetMoveState() const { return State; }
	const FMonsterMoveStats& GetMoveStats() const { return Stats; }
	bool IsOnRubble() const;

	const FMonsterFight& GetFight() const { return Fight; }
	const FMonsterFightStats& GetFightStats() const { return FightStats; }
	/** m/s along its heading */
	double GetForwardSpeed() const;

	void Press(EStrikeClass Class);
	/** A button goes down, and comes up again. */
	void PressMove(EMonsterMove Move);
	void ReleaseMove(EMonsterMove Move);
	/** Nothing moves it and nothing it is told counts, before a fight and after it. */
	void SetHalted(bool bInHalted) { bHalted = bInHalted; }
	bool IsHalted() const { return bHalted; }
	void Fall();
	void Rise() { Fight.Rise(FightStats); }
	/** Seconds this monster has lived, not counting its hit pauses. */
	double GetLived() const { return Lived; }
	void AddPause(double Seconds) { Fight.Pause = FMath::Max(Fight.Pause, Seconds); }
	/** Moves it out of another body, in metres, and takes away the speed into that body. */
	void PushOut(const FVector2D& Out);
	void ScaleSpeed(double Share) { Velocity *= Share; }
	void TakeHit(const FStrikeOutcome& Outcome);

	/** True once for every step in which a blow was landing. */
	bool TakeStriking() { const bool bWas = Fight.bStriking; Fight.bStriking = false; return bWas; }
	bool TakeWave() { const bool bWas = Fight.bWave; Fight.bWave = false; return bWas; }
	/** Remembers a victim. False if this strike already hit it. */
	bool MarkStruck(uint32 Id);

	/** A building fell on it. False if it is still protected from the last one. */
	bool Pin(const FVector2D& Way);

	FMonsterCrashed OnCrash;

	virtual float GetMaxSpeed() const override;
	virtual void CalcVelocity(float DeltaTime, float Friction, bool bFluid, float BrakingDeceleration) override;
	virtual void PhysicsRotation(float DeltaTime) override;
	/** Changing who controls a monster stops it and stands it up. Neither may happen to one that is flying from a hit. */
	virtual void StopMovementImmediately() override;
	virtual void SetDefaultMovementMode() override;
	virtual void HandleImpact(const FHitResult& Hit, float TimeSlice, const FVector& MoveDelta) override;

protected:
	virtual void PerformMovement(float DeltaTime) override;
	virtual void ProcessLanded(const FHitResult& Hit, float RemainingTime, int32 Iterations) override;

private:
	FMonsterMoveStats Stats;
	FMonsterMoveState State;
	bool IsThrown() const { return Fight.State == EMonsterState::Launched || Fight.State == EMonsterState::Shoved; }

	FMonsterFightStats FightStats;
	FMonsterFight Fight;
	bool bSprint = false;
	bool bHalted = false;
	double Lived = 0.0;
	/** Looks where this step leads and breaks through whatever gives way, before the engine stops the monster at the wall. */
	void BreakThrough(double Dt);
	void StopIgnoringLeftBuildings();

	/** What this launch already crashed into */
	TArray<TWeakObjectPtr<UObject>> Crashed;
	/** Buildings it is inside of, or on its way through */
	TArray<TWeakObjectPtr<ADestructibleBuilding>> Inside;
	/** A strong wall ended this step. */
	bool bStoppedDead = false;
};
