#pragma once

#include "GameFramework/CharacterMovementComponent.h"
#include "Rules/FightRules.h"
#include "Rules/MoveRules.h"
#include "MonsterMovementComponent.generated.h"

class ADestructibleBuilding;
class AMonsterCharacter;
class ARubblePile;
class UMonsterData;

/** A monster ran or was thrown into something solid. */
struct FMonsterCrash
{
	/** Null for anything that can't break */
	ADestructibleBuilding* Building = nullptr;
	/** Whatever it was */
	AActor* Thing = nullptr;
	/** m/s, straight into what it hit, and which way it was going */
	double Speed = 0.0;
	FVector2D Direction = FVector2D(1.0, 0.0);
	/** Not on its own feet, so it hurts */
	bool bThrown = false;
	/** It comes out on the other side. */
	bool bThrough = false;
};
DECLARE_MULTICAST_DELEGATE_OneParam(FMonsterCrashed, const FMonsterCrash&);
DECLARE_MULTICAST_DELEGATE_TwoParams(FMonsterMoveTold, EMonsterMove, EMoveNews);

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

	/** A short tap on the light or the heavy button */
	void Press(EStrikeClass Class);
	/** A button goes down, and comes up again. */
	void PressMove(EMonsterMove Move);
	void ReleaseMove(EMonsterMove Move);
	/** Nobody is at the buttons any more. */
	void ReleaseAll() { Fight.ReleaseAll(); }
	/** Nothing moves it and nothing it is told counts, before a fight and after it. It drops whatever it was doing. */
	void SetHalted(bool bInHalted);
	/** From now on nothing it is told counts either, but it ends what it has begun. */
	void Finish();
	bool IsHalted() const { return bHalted; }

	/** Whom it has in its grip, and in whose grip it is */
	AMonsterCharacter* GetRival() const { return Rival.Get(); }
	AMonsterCharacter* GetHolder() const { return Holder.Get(); }
	/** The rubble it is rebuilding from, or was last */
	const ARubblePile* GetPile() const { return Pile.Get(); }
	/** Seconds left of Unchained, 0 when it isn't */
	double GetUnchained() const { return Fight.Unchained; }
	/** Curled up and on its way */
	bool IsRolling() const { return Fight.bHolding && Fight.Doing(FightStats, EMoveKind::Roll); }
	/** In the air by its own strength */
	bool IsLeaping() const;
	bool IsDragged() const;
	void Fall();
	void Rise() { Fight.Rise(FightStats); }
	/** Seconds this monster has lived, not counting its hit pauses. */
	double GetLived() const { return Lived; }
	void AddPause(double Seconds) { Fight.Pause = FMath::Max(Fight.Pause, Seconds); }
	/** Moves it out of another body, in metres, and takes away the speed into that body. */
	void PushOut(const FVector2D& Out);
	void ScaleSpeed(double Share) { Velocity *= Share; }
	void TakeHit(const FStrikeOutcome& Outcome);
	/** Ran into something that didn't give way: thrown back, and open. Metres per second. */
	void Rebound(double Seconds, const FVector& Speed);

	/** Takes a rival into its grip. */
	void Catch(AMonsterCharacter& Victim);
	/** Lets go without a throw. The one who struggled free leaves it open for a moment. */
	void LoseGrip(double Open);
	void BeHeldBy(AMonsterCharacter& NewHolder, double Seconds);
	/** Out of the grip, and able to move */
	void BeLetGo();
	bool TakeThrows() { const bool bWas = Fight.bThrows; Fight.bThrows = false; return bWas; }
	/** How far it is from where its holder wants it, in metres. A building can keep it back. */
	double GetTornFrom() const;
	/** Degrees it has turned round its own length, lying or flying */
	double GetRolled() const { return Rolled; }
	/** On which side it hangs in a rival's jaws: 1 is right, -1 left */
	double GetHeldSide() const { return HeldSide; }
	void EndHold() { Fight.EndHold(); }
	/** Where the stick points, or straight ahead */
	FVector2D GetAim() const;

	/** True once for every step in which a blow was landing. */
	bool TakeStriking() { const bool bWas = Fight.bStriking; Fight.bStriking = false; return bWas; }
	bool TakeWave() { const bool bWas = Fight.bWave; Fight.bWave = false; return bWas; }
	/** Remembers a victim. False if this strike already hit it. */
	bool MarkStruck(uint32 Id);
	/** This move found its rival, so it doesn't count as a miss. */
	void MarkConnected() { Fight.bConnected = true; }

	/** A building fell on it. False if it is still protected from the last one. */
	bool Pin(const FVector2D& Way);

	FMonsterCrashed OnCrash;
	/** Everything there is to say about its moves, refusals included */
	FMonsterMoveTold OnMove;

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
	/** Nobody else may stop it now: it flies from a hit, from its own leap, or hangs in a grip. */
	bool IsSwept() const { return IsThrown() || IsLeaping() || Fight.State == EMonsterState::Held; }

	FMonsterFightStats FightStats;
	FMonsterFight Fight;
	bool bSprint = false;
	bool bHalted = false;
	double Lived = 0.0;
	/** Seconds from the part of a frame that is being computed to the end of that frame */
	double FrameLeft = 0.0;
	void LoseGears();
	/** Looks where this step leads and breaks through whatever gives way, before the engine stops the monster at the wall. */
	void BreakThrough(double Dt);
	/** Whether a building lets it through on its own feet: m/s, and how steeply it comes, from 0 to 1 */
	bool WadesThrough(const ADestructibleBuilding& Building, double Speed, double In) const;
	void StopIgnoringLeftBuildings();

	/** What this launch already crashed into */
	TArray<TWeakObjectPtr<UObject>> Crashed;
	/** Buildings it is inside of, or on its way through */
	TArray<TWeakObjectPtr<ADestructibleBuilding>> Inside;
	/** A strong wall ended this step. */
	bool bStoppedDead = false;

	// What the moves do to its movement, in MonsterMoves.cpp.
	FFightSenses Sense() const;
	void TellNews();
	/** Does what the fight just decided: takes off, starts to roll, heals. */
	void ActOnFight(double Dt);
	void Leap(const FVector& Speed);
	void Hop(const FMonsterSpecial& Special);
	void FindWall(const FMonsterSpecial& Special);
	void KickOff(const FMonsterSpecial& Special);
	void Pounce(const FMonsterSpecial& Special);
	ARubblePile* NearestPile(const FMonsterSpecial& Special) const;
	void Rebuild(const FMonsterSpecial& Special);
	/** What a move leaves of its speed and turning */
	void LimitInput(FMonsterMoveInput& Input) const;
	/** The way it is moving, or facing when it stands */
	FVector2D Going() const;
	/** Unchained, not even a tower stops her: she comes round along it in time and keeps running. */
	void GlanceOff();
	/** A wall that won't give way, how steeply a way leads into it, from 0 to 1, and how far off it is, in metres */
	struct FStop
	{
		ADestructibleBuilding* Building = nullptr;
		FVector2D Normal = FVector2D(1.0, 0.0);
		double In = 0.0;
		double Off = 0.0;
		/** Where she would stand then */
		FVector At = FVector::ZeroVector;
	};
	bool FindStop(const FVector& From, const FVector2D& Way, double Within, FStop& Out) const;
	void DropFromGrip();
	/** Where its holder wants it, in metres */
	FVector HeldAt() const;
	double HeldYaw() const;
	/** Speed that a body inside a building keeps until it is out, and the way out for one that stopped in there. */
	void LeaveBuildings();
	/** The visible body lies far beyond its capsule: small houses under it break, and it comes out of every wall that stands. In flight it comes round, to hit a wall with its flank. */
	void LieClear(double Dt);
	/** Thrown or knocked over sideways it rolls on, until it lies on its back or on its face. */
	void RollOver(double Dt);
	/** Which way it goes over when it is beaten, or nothing if it is lying already */
	FVector2D Topples() const;
	void PartFromMonsters();

	TWeakObjectPtr<AMonsterCharacter> Rival;
	TWeakObjectPtr<AMonsterCharacter> Holder;
	/** Whoever it held or was held by. They pass through each other until they are apart. */
	TArray<TWeakObjectPtr<AMonsterCharacter>> Parting;
	/** Where it was when it was grabbed, seen from its holder, in metres, and on which side it is dragged */
	FVector HeldFrom = FVector::ZeroVector;
	double HeldSide = 1.0;
	/** Speed when the move began, and speed to run on with after a hop. Below 0 there is none. */
	double RunIn = 0.0;
	double RunOn = -1.0;
	/** Degrees that a lying body still has to come round to get out of a wall, and how fast it does and slides, in degrees/s and m/s */
	double LieTurn = 0.0;
	double LieSpin = 0.0;
	double LieSlide = 0.0;
	double Rolled = 0.0;
	double RollSpeed = 0.0;
	/** Where she swings to instead of running into a wall, and which way a wall right beside her faces. Zero for none. */
	FVector2D Swing = FVector2D::ZeroVector;
	FVector2D WallBeside = FVector2D::ZeroVector;
	bool bWall = false;
	FVector WallPoint = FVector::ZeroVector;
	FVector2D WallNormal = FVector2D(1.0, 0.0);
	TWeakObjectPtr<ADestructibleBuilding> Wall;
	TWeakObjectPtr<ARubblePile> Pile;
};
