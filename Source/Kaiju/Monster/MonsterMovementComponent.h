#pragma once

#include "GameFramework/CharacterMovementComponent.h"
#include "Rules/FightRules.h"
#include "Rules/MoveRules.h"
#include "MonsterMovementComponent.generated.h"

class UMonsterData;

/** m/s, straight into what it hit */
DECLARE_MULTICAST_DELEGATE_TwoParams(FMonsterCrash, UPrimitiveComponent* /*Into*/, double /*Speed*/);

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

	FMonsterCrash OnCrash;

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
	double Lived = 0.0;
	/** What this launch already crashed into */
	TArray<TWeakObjectPtr<UPrimitiveComponent>> Crashed;
};
