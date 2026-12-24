#pragma once

#include "CoreMinimal.h"
#include "Rules/MonsterPose.h"
#include "FightRules.generated.h"

UENUM(BlueprintType)
enum class EStrikeClass : uint8 { Light, Heavy };

UENUM(BlueprintType)
enum class EHitReaction : uint8 { None, Flinch, Shove, Launch };

UENUM(BlueprintType)
enum class EMonsterState : uint8 { Free, Attacking, Flinching, Shoved, Launched, GettingUp, Pinned, Fallen };

/** The seven moves, by the button that starts them. What each one does is the monster's own. */
UENUM(BlueprintType)
enum class EMonsterMove : uint8
{
	Light,
	Heavy,
	/** Brace, Sidestep */
	Guard,
	/** Hurl, Drag */
	Grab,
	/** Avalanche, Wall kick */
	Travel,
	/** Rebuild, Pounce */
	Signature,
	/** Landslide, Unchained */
	Ultimate
};

/** One blow. A light attack is several in a row, a heavy is one. Metres, m/s, seconds and degrees. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterStrike
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, Category = "Timing")
	float WindUp = 0.35f;

	UPROPERTY(EditAnywhere, Category = "Timing")
	float Active = 0.12f;

	UPROPERTY(EditAnywhere, Category = "Timing")
	float Recovery = 0.4f;

	/** By gear, from no gear up. The last entry counts for every gear after it. */
	UPROPERTY(EditAnywhere, Category = "Hit")
	TArray<float> Damage = { 45.f };

	/** How far from the attacker's middle it reaches, and how far to each side of straight ahead. */
	UPROPERTY(EditAnywhere, Category = "Hit")
	float Reach = 29.f;

	UPROPERTY(EditAnywhere, Category = "Hit")
	float HalfArc = 45.f;

	/** Speed of the blow itself, before the monsters' masses count. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	float Speed = 0.f;

	/** Share of the attacker's own running speed added to it. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	float RunningShare = 0.f;

	/** A body blow lunges at least this fast. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	float LungeSpeed = 0.f;

	/** The first gear it launches from. -1 never launches. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	int32 LaunchFromGear = -1;

	/** When it doesn't launch, it pushes the victim along the ground. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	bool bShoves = false;

	UPROPERTY(EditAnywhere, Category = "Launch")
	float LaunchAngle = 20.f;

	UPROPERTY(EditAnywhere, Category = "Launch")
	float FlinchTime = 0.2f;

	/** Attacker's speed left after a body blow lands. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	float SpeedKept = 1.f;

	/** How much the stick still counts while attacking. */
	UPROPERTY(EditAnywhere, Category = "Feel")
	float Steering = 0.f;

	/** The shockwave when it comes down, hit or miss: how far it goes, and how fast it throws a car up. 0 is none. */
	UPROPERTY(EditAnywhere, Category = "Feel")
	float WaveRadius = 0.f;

	UPROPERTY(EditAnywhere, Category = "Feel")
	float WaveLift = 0.f;

	/** At the end of the wind-up, and at the end of the blow. */
	UPROPERTY(EditAnywhere, Category = "Feel")
	FMonsterPose WindUpPose;

	UPROPERTY(EditAnywhere, Category = "Feel")
	FMonsterPose StrikePose;

	float Length() const { return WindUp + Active + Recovery; }
	float DamageAt(int32 Gear) const { return Damage[FMath::Clamp(Gear, 0, Damage.Num() - 1)]; }
};

/** How one monster fights, and how it takes a hit. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterFightStats
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, Category = "Attacks")
	TArray<FMonsterStrike> Light;

	UPROPERTY(EditAnywhere, Category = "Attacks")
	TArray<FMonsterStrike> Heavy;

	/** Speed kept when a launched monster first touches the ground. */
	UPROPERTY(EditAnywhere, Category = "Launched")
	float TouchdownKeep = 0.5f;

	/** m/s lost each second while sliding, and while shoved. */
	UPROPERTY(EditAnywhere, Category = "Launched")
	float SlideBrake = 20.f;

	UPROPERTY(EditAnywhere, Category = "Launched")
	float ShoveBrake = 30.f;

	/** Starts to get up once it slides slower than this. */
	UPROPERTY(EditAnywhere, Category = "Launched")
	float StandUpSpeed = 2.f;

	UPROPERTY(EditAnywhere, Category = "Launched")
	float GetUpTime = 1.2f;

	/** Can't be launched again this long after getting up. */
	UPROPERTY(EditAnywhere, Category = "Launched")
	float SafeTime = 0.5f;

	/** Under a fallen building, and how much every press of a button takes off that. */
	UPROPERTY(EditAnywhere, Category = "Crushed")
	float PinTime = 1.5f;

	UPROPERTY(EditAnywhere, Category = "Crushed")
	float MashGain = 0.12f;

	/** No second building can crush it this long after getting out. */
	UPROPERTY(EditAnywhere, Category = "Crushed")
	float CrushSafeTime = 3.f;

	const TArray<FMonsterStrike>& Strikes(EStrikeClass Class) const { return Class == EStrikeClass::Light ? Light : Heavy; }
};

/** What a hit needs to know about each monster, taken before any hit of that moment is applied. */
struct FFighter
{
	double Mass = 1.0;
	int32 Gear = 0;
	EMonsterState State = EMonsterState::Free;
	EStrikeClass Attack = EStrikeClass::Light;
	/** Its blow is on the way or landing, not recovering. */
	bool bCommitted = false;
	bool bSafe = false;
};

struct FStrikeOutcome
{
	double Damage = 0.0;
	/** Both monsters freeze this long. */
	double Pause = 0.0;
	EHitReaction Reaction = EHitReaction::None;
	/** m/s */
	FVector Velocity = FVector::ZeroVector;
	double FlinchTime = 0.0;
	bool bDropsGears = false;
};

/** What a monster is doing in the fight. Advanced only by the functions below. */
struct KAIJU_API FMonsterFight
{
	EMonsterState State = EMonsterState::Free;

	EStrikeClass Attack = EStrikeClass::Light;
	int32 StrikeIndex = 0;
	/** Seconds into this strike */
	double StrikeTime = 0.0;
	/** Fastest and highest gear since the button was pressed, so running into the victim doesn't weaken the blow. */
	double RunSpeed = 0.0;
	int32 RunGear = 0;
	/** Who this strike has already hit */
	TArray<uint32> Struck;

	/** Set while a blow lands and when its shockwave starts. Whoever acts on them clears them. */
	bool bStriking = false;
	bool bWave = false;

	/** Both monsters freeze while this runs. The longest pause counts; they never add up. */
	double Pause = 0.0;

	double StateTime = 0.0;
	double SafeTime = 0.0;
	double CrushSafeTime = 0.0;
	/** Presses while pinned, not counted off yet */
	int32 Mashed = 0;
	bool bTouchedDown = false;

	TOptional<EStrikeClass> Waiting;
	double WaitingFor = 0.0;

	const FMonsterStrike* Strike(const FMonsterFightStats& Stats) const;
	FFighter Snapshot(const FMonsterFightStats& Stats, double Mass, int32 Gear) const;

	/** A button press. Starts this very moment if it can, otherwise as soon as it can. */
	void Press(EStrikeClass Class, double Speed, int32 Gear);

	/** Uses up the hit pause and returns what is left of the step. */
	double SpendPause(double Dt);

	void Advance(const FMonsterFightStats& Stats, double Speed, int32 Gear, bool bOnGround, double Dt);
	void TakeHit(const FMonsterFightStats& Stats, const FStrikeOutcome& Outcome);
	/** A building came down on it. False if it is still protected from the last one. */
	bool Pin(const FMonsterFightStats& Stats);
	/** Out of health: down and helpless until Rise. */
	void Fall();
	void Rise(const FMonsterFightStats& Stats);
	/** On the ground and unable to do anything */
	bool IsDown() const { return State == EMonsterState::Launched || State == EMonsterState::GettingUp || State == EMonsterState::Pinned || State == EMonsterState::Fallen; }

private:
	bool ChainWaits(const FMonsterFightStats& Stats) const;
	/** Seconds this monster would still have been open without another hit. */
	double Owed(const FMonsterFightStats& Stats) const;
	void Begin(EStrikeClass Class, int32 Index, double Time, double Speed, int32 Gear);
	void BeFree();
};

namespace KaijuRules
{
	/** The one function that decides every hit. Direction is where the victim goes, on the ground. */
	KAIJU_API FStrikeOutcome ResolveStrike(const FFighter& Attacker, const FFighter& Victim, const FMonsterStrike& Strike, double Speed, const FVector2D& Direction);

	/** Whether a strike reaches. ToVictim is from middle to middle, in metres; Facing is in degrees. */
	KAIJU_API bool Reaches(const FMonsterStrike& Strike, const FVector2D& ToVictim, double Facing, double VictimRadius);

	/** The same for a long body, from its tail end to its front: any part of it will do. */
	KAIJU_API bool ReachesBody(const FMonsterStrike& Strike, const FVector2D& ToTail, const FVector2D& ToFront, double Facing, double VictimRadius);
}
