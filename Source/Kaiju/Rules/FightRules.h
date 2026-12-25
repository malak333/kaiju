#pragma once

#include "CoreMinimal.h"
#include "Rules/MonsterPose.h"
#include "FightRules.generated.h"

UENUM(BlueprintType)
enum class EStrikeClass : uint8 { Light, Heavy };

UENUM(BlueprintType)
enum class EHitReaction : uint8
{
	None,
	Flinch,
	Shove,
	Launch,
	/** Open for a moment, and unable to answer */
	Stagger,
	/** Pressed to the ground, until it has struggled free */
	Pin
};

UENUM(BlueprintType)
enum class EMonsterState : uint8
{
	Free,
	/** Busy with a move that can hurt a rival */
	Attacking,
	Flinching,
	Shoved,
	Launched,
	GettingUp,
	Pinned,
	Fallen,
	/** Busy with a move that can't: Brace, Sidestep, Wall kick, Rebuild, Unchained */
	Acting,
	/** In a rival's hands or jaws */
	Held,
	/** Open, after a missed Pounce, a run into a Brace, or a rival's Pounce */
	Staggered
};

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
inline constexpr int32 MonsterMoves = 7;

/** What a move does. FMonsterFight has one small set of rules for each. */
UENUM(BlueprintType)
enum class EMoveKind : uint8
{
	/** One blow, or several in a row */
	Blows,
	/** Stands firm for as long as the button is down */
	Brace,
	/** A hop that keeps speed and gear, and that blows miss */
	Sidestep,
	/** Lifts a rival and throws it */
	Hurl,
	/** Bites on and runs with it */
	Drag,
	Roll,
	/** Off a wall, or a long low jump where there is none */
	WallKick,
	/** Turns rubble into health */
	Rebuild,
	Pounce,
	/** A blow all around that brings down what is damaged */
	Landslide,
	Unchained
};

/** What the HUD and the effects may want to say about a move. */
UENUM(BlueprintType)
enum class EMoveNews : uint8
{
	/** The button did something, this very moment. */
	Begins,
	/** The wind-up is over. */
	Goes,
	/** It has a rival in its grip, and lets go of it by throwing it. */
	Grabs,
	Throws,
	/** The rival struggled free. */
	LosesGrip,
	/** A blow passed through where it just was. */
	Dodges,
	/** Rebuild gave its health, and used up the pile. */
	Heals,
	/** Pounced and hit nothing. */
	Misses,
	/** A hit ended it early. */
	Interrupted,
	Ends,
	/** Refused, so nothing happens: no rubble within reach, nothing to heal, the meter isn't full, or it is too soon. */
	NeedsRubble,
	NeedsWounds,
	NeedsMeter,
	TooSoon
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

	/** For a move that hits as hard as it is fast: the speed at which Damage reaches its last entry. 0 goes by gear. */
	UPROPERTY(EditAnywhere, Category = "Hit")
	float FullSpeed = 0.f;

	/** Hits on every side at once, and sends everyone away from the middle. */
	UPROPERTY(EditAnywhere, Category = "Hit")
	bool bAllAround = false;

	/** Light blows don't stop it before it has landed. */
	UPROPERTY(EditAnywhere, Category = "Hit")
	bool bArmoured = false;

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

	/** Strong enough to throw someone with a weak back off its feet from behind, even when it wouldn't otherwise. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	bool bTripsFromBehind = false;

	/** Pins whoever is not much heavier, and staggers everyone else for this long. 0 does neither. */
	UPROPERTY(EditAnywhere, Category = "Launch")
	float StaggerTime = 0.f;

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

	/** The longest it can be held, in seconds: a charge, a brace, a roll, a grip, a flight. 0 can't be held. */
	UPROPERTY(EditAnywhere, Category = "Holding")
	float Hold = 0.f;

	/** Held back before the swing, it gains up to this share of damage and launch speed. */
	UPROPERTY(EditAnywhere, Category = "Holding")
	float ChargeBonus = 0.f;

	/** What the body settles into while it holds. */
	UPROPERTY(EditAnywhere, Category = "Holding")
	FMonsterPose HoldPose;

	float Length() const { return WindUp + Active + Recovery; }
	/** The swing starts a little before the rules let the blow land, so it is passing the middle when it does. */
	double SwingStart() const { return FMath::Max(WindUp * 0.5, WindUp - Active * 2.0); }
	/** When it stops to be held. A charge waits with the arm back; everything else once it is under way. */
	double HoldsAt() const { return ChargeBonus > 0.f ? SwingStart() : WindUp + Active; }
	float DamageAt(int32 Gear) const { return Damage[FMath::Clamp(Gear, 0, Damage.Num() - 1)]; }
	double DamageAt(int32 Gear, double AtSpeed) const;
};

/** Any move that is not just a row of blows. Metres, m/s, seconds and degrees. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterSpecial
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, Category = "Move")
	EMoveKind Kind = EMoveKind::Blows;

	/** Its timing, its hit and its poses */
	UPROPERTY(EditAnywhere, Category = "Move", meta = (ShowOnlyInnerProperties))
	FMonsterStrike Strike;

	/** From its end until it can start again */
	UPROPERTY(EditAnywhere, Category = "Move")
	float Cooldown = 0.f;

	/** Sidestep, Wall kick, Pounce: how far it goes, by gear, and Pounce: how fast. */
	UPROPERTY(EditAnywhere, Category = "Travel")
	TArray<float> Distance;

	/** The speed of a leap by gear, or the top speed of a roll. A Wall kick is never slower than this. */
	UPROPERTY(EditAnywhere, Category = "Travel")
	TArray<float> Speed;

	/** How fast a leap goes up, or how hard a roll speeds up. */
	UPROPERTY(EditAnywhere, Category = "Travel")
	float Push = 0.f;

	/** Degrees per second: a roll steers this fast, Hurl turns this fast towards the stick. */
	UPROPERTY(EditAnywhere, Category = "Travel")
	float Turn = 0.f;

	/** A Pounce bends towards a rival this close to its way, in degrees. */
	UPROPERTY(EditAnywhere, Category = "Travel")
	float AimHelp = 0.f;

	/** How near a wall to kick off or a pile to rebuild from has to be, and how far Landslide topples what is damaged. */
	UPROPERTY(EditAnywhere, Category = "Reach")
	float Within = 0.f;

	/** Sidestep: how long blows miss. Unchained: how long it runs. */
	UPROPERTY(EditAnywhere, Category = "Effect")
	float Lasts = 0.f;

	/** Rebuild: health given back. Wall kick: damage to the building. */
	UPROPERTY(EditAnywhere, Category = "Effect")
	float Amount = 0.f;

	/** How long it is open after hitting nothing, or after running into something solid. */
	UPROPERTY(EditAnywhere, Category = "Effect")
	float OpenTime = 0.f;

	/** How long a rival stays in its grip at most. Every press of the rival takes MashGain off that. */
	UPROPERTY(EditAnywhere, Category = "Grip")
	float Grip = 0.f;

	/** How much a rival of its own mass slows it down: speed is divided by 1 + this x their mass over its own. */
	UPROPERTY(EditAnywhere, Category = "Grip")
	float Drag = 0.f;

	/** The end of a throw, or of a long move. Empty goes straight back to standing. */
	UPROPERTY(EditAnywhere, Category = "Move")
	FMonsterPose EndPose;

	static float ByGear(const TArray<float>& Numbers, int32 Gear) { return Numbers.IsEmpty() ? 0.f : Numbers[FMath::Clamp(Gear, 0, Numbers.Num() - 1)]; }
};

/** What standing firm is worth. */
USTRUCT(BlueprintType)
struct KAIJU_API FBraceStats
{
	GENERATED_BODY()

	/** Degrees to each side of straight ahead */
	UPROPERTY(EditAnywhere, Category = "Brace")
	float HalfArc = 60.f;

	/** Share of the damage that still comes through, of light and of heavy blows */
	UPROPERTY(EditAnywhere, Category = "Brace")
	float FromLight = 0.2f;

	UPROPERTY(EditAnywhere, Category = "Brace")
	float FromHeavy = 0.3f;

	/** Heavy blows push him back at this share of what they would launch him with, and never faster than Fastest m/s. */
	UPROPERTY(EditAnywhere, Category = "Brace")
	float Shove = 0.35f;

	UPROPERTY(EditAnywhere, Category = "Brace")
	float Fastest = 9.f;

	/** Whoever runs into him is thrown back this fast and is open this long. */
	UPROPERTY(EditAnywhere, Category = "Brace")
	float Rebound = 21.f;

	UPROPERTY(EditAnywhere, Category = "Brace")
	float OpenTime = 1.1f;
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

	UPROPERTY(EditAnywhere, Category = "Moves")
	FMonsterSpecial Guard;

	UPROPERTY(EditAnywhere, Category = "Moves")
	FMonsterSpecial Grab;

	UPROPERTY(EditAnywhere, Category = "Moves")
	FMonsterSpecial Travel;

	UPROPERTY(EditAnywhere, Category = "Moves")
	FMonsterSpecial Signature;

	UPROPERTY(EditAnywhere, Category = "Moves")
	FMonsterSpecial Ultimate;

	UPROPERTY(EditAnywhere, Category = "Moves")
	FBraceStats Brace;

	/** m/s at least, for a blow from behind that trips. 0: its back is as strong as its front. */
	UPROPERTY(EditAnywhere, Category = "Moves")
	float WeakBack = 0.f;

	/** Points of damage that fill the ultimate, and what a point taken counts against a point dealt. */
	UPROPERTY(EditAnywhere, Category = "Ultimate")
	float UltimateNeeds = 1500.f;

	UPROPERTY(EditAnywhere, Category = "Ultimate")
	float UltimateFromTaken = 0.5f;

	/** Damage dealt after rising from an early fall */
	UPROPERTY(EditAnywhere, Category = "Ultimate")
	float RageBonus = 0.15f;

	/** Can't be grabbed, or staggered, again this long after the last time. */
	UPROPERTY(EditAnywhere, Category = "Grabbed")
	float GrabSafeTime = 2.f;

	UPROPERTY(EditAnywhere, Category = "Grabbed")
	float StaggerSafeTime = 2.5f;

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

	TConstArrayView<FMonsterStrike> Strikes(EMonsterMove Move) const;
	/** Null for the light and the heavy attack */
	const FMonsterSpecial* Special(EMonsterMove Move) const;
	EMoveKind KindOf(EMonsterMove Move) const { return Special(Move) ? Special(Move)->Kind : EMoveKind::Blows; }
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
	bool bPinSafe = false;
	bool bStaggerSafe = false;
	/** Blows miss it. */
	bool bGone = false;
	/** Standing firm. What that is worth is in Brace. */
	bool bBraced = false;
	FBraceStats Brace;
	double WeakBack = 0.0;
	/** Degrees between where it faces and whoever hits it: 0 is face to face, 180 from behind. */
	double OffFront = 0.0;
	/** Times the damage, and times the launch speed, for a charged blow or an enraged monster */
	double Might = 1.0;
	double Force = 1.0;
};

struct FStrikeOutcome
{
	double Damage = 0.0;
	/** Both monsters freeze this long. */
	double Pause = 0.0;
	EHitReaction Reaction = EHitReaction::None;
	/** m/s */
	FVector Velocity = FVector::ZeroVector;
	/** Seconds a flinch or a stagger lasts */
	double FlinchTime = 0.0;
	bool bDropsGears = false;
	/** It missed, because the victim had just hopped away. */
	bool bDodged = false;
	/** Met a Brace: the victim stands, whatever Velocity pushes it back with. */
	bool bBraced = false;
	/** What running into a Brace does to the attacker: seconds it is open, and the speed it is thrown back with. */
	double Backfire = 0.0;
	FVector BackfireVelocity = FVector::ZeroVector;
};

/** What a monster knows about itself and its surroundings when it wants to start something. */
struct FFightSenses
{
	/** m/s */
	double Speed = 0.0;
	int32 Gear = 0;
	bool bOnGround = true;
	/** A pile of rubble is within reach of a Rebuild. */
	bool bPile = false;
	/** It has lost health that a Rebuild could give back. */
	bool bWounded = true;
	double Ultimate = 0.0;
};

/** What a monster is doing in the fight. Advanced only by the functions below. */
struct KAIJU_API FMonsterFight
{
	EMonsterState State = EMonsterState::Free;

	/** The move it is busy with, or was last, and whether that hits like a light or a heavy attack */
	EMonsterMove Move = EMonsterMove::Light;
	EStrikeClass Attack = EStrikeClass::Light;
	int32 StrikeIndex = 0;
	/** Seconds into this strike. It stands still while the move is held. */
	double StrikeTime = 0.0;
	bool bHolding = false;
	double HoldTime = 0.0;
	/** 0 to 1, how long a charged blow was held */
	double Charge = 0.0;
	/** Fastest and highest gear since the button was pressed, so running into the victim doesn't weaken the blow. */
	double RunSpeed = 0.0;
	int32 RunGear = 0;
	/** Who this strike has already hit */
	TArray<uint32> Struck;
	/** This move hit a rival. */
	bool bConnected = false;

	/** Set while a blow lands and when its shockwave starts. Whoever acts on them clears them. */
	bool bStriking = false;
	bool bWave = false;
	/** Set when a move begins, when its wind-up is over, and when it lets go of what it holds. The movement acts on them. */
	bool bBegins = false;
	bool bGoes = false;
	bool bThrows = false;

	/** Both monsters freeze while this runs. The longest pause counts; they never add up. */
	double Pause = 0.0;

	double StateTime = 0.0;
	double SafeTime = 0.0;
	double CrushSafeTime = 0.0;
	double GrabSafeTime = 0.0;
	double StaggerSafeTime = 0.0;
	/** Until each move can be used again */
	double Cooldowns[MonsterMoves] = {};
	/** Seconds of the last gear that nothing can take away */
	double Unchained = 0.0;
	/** Presses while pinned or held, not counted off yet */
	int32 Mashed = 0;
	bool bTouchedDown = false;
	/** Out of health, from the blow that did it until it rises. In the air it isn't lying yet. */
	bool bBeaten = false;

	TOptional<EMonsterMove> Waiting;
	double WaitingFor = 0.0;
	/** What there is to say, in the order it happened. Whoever tells it empties it. */
	TArray<TPair<EMonsterMove, EMoveNews>> News;

	/** The blow it is busy with, whatever the move */
	const FMonsterStrike* Strike(const FMonsterFightStats& Stats) const;
	/** Null unless it is busy with that kind of move */
	const FMonsterSpecial* Doing(const FMonsterFightStats& Stats, EMoveKind Kind) const;
	FFighter Snapshot(const FMonsterFightStats& Stats, double Mass, int32 Gear) const;

	/** A button goes down. Starts this very moment if it can, otherwise as soon as it can. */
	void Press(const FMonsterFightStats& Stats, EMonsterMove Button, const FFightSenses& Now);
	void Release(EMonsterMove Button);
	void ReleaseAll() { Down = 0; }
	bool IsPressed(EMonsterMove Button) const { return (Down & (1u << (int32)Button)) != 0; }

	/** Uses up the hit pause and returns what is left of the step. */
	double SpendPause(double Dt);

	void Advance(const FMonsterFightStats& Stats, const FFightSenses& Now, double Dt);
	void TakeHit(const FMonsterFightStats& Stats, const FStrikeOutcome& Outcome);
	/** A building came down on it. False if it is still protected from the last one. */
	bool Pin(const FMonsterFightStats& Stats);
	/** Open and unable to act. It ends whatever it was doing. */
	void Stagger(double Seconds);

	void Tell(EMoveNews What) { News.Emplace(Move, What); }

	/** Whether a rival's hands may close on it right now */
	bool CanBeGrabbed() const;
	/** The rival's side of a grab, and the end of it. */
	void BeHeld(double Seconds);
	void BeLetGo(const FMonsterFightStats& Stats);
	/** The grabber's side: it has someone. */
	void Catch(const FMonsterFightStats& Stats);
	/** It has someone in its grip this moment. */
	bool IsGripping(const FMonsterFightStats& Stats) const;
	/** The rival struggled free, or something tore them apart. */
	void LoseGrip(double Open);
	/** Lets a held move go on to its end: a roll that hits a wall, a drag that is torn loose. */
	void EndHold() { bStop = true; }

	/** Out of health: down and helpless until Rise. Whoever is thrown or in the air flies on first, and lies where it comes to rest. */
	void Fall(bool bOnGround);
	/** Beaten, and its legs don't hold it any longer. It can still slide a long way like that. */
	bool GivesWay() const;
	void Rise(const FMonsterFightStats& Stats);
	/** Drops whatever it is doing. Who is flying or lying down still lands and gets up. */
	void Halt();
	/** On the ground and unable to do anything */
	bool IsDown() const { return State == EMonsterState::Launched || State == EMonsterState::GettingUp || State == EMonsterState::Pinned || State == EMonsterState::Fallen; }
	bool IsBusy() const { return State == EMonsterState::Attacking || State == EMonsterState::Acting; }
	/** Moves by its own strength */
	bool IsOnOwnFeet() const { return State == EMonsterState::Free || IsBusy(); }

private:
	bool ChainWaits(const FMonsterFightStats& Stats) const;
	/** Seconds this monster would still have been open without another hit. */
	double Owed(const FMonsterFightStats& Stats) const;
	/** Why it can't start this now, if it can't */
	TOptional<EMoveNews> Refuses(const FMonsterFightStats& Stats, EMonsterMove Wanted, const FFightSenses& Now) const;
	/** Refuses out loud, or begins. */
	void Try(const FMonsterFightStats& Stats, EMonsterMove Wanted, const FFightSenses& Now);
	void Begin(const FMonsterFightStats& Stats, EMonsterMove Wanted, int32 Index, double Time, const FFightSenses& Now);
	void AdvanceMove(const FMonsterFightStats& Stats, const FFightSenses& Now, double Dt);
	bool StaysHeld(const FMonsterFightStats& Stats, const FMonsterStrike& Current, const FFightSenses& Now) const;
	void LetGo(const FMonsterFightStats& Stats, const FMonsterStrike& Current);
	/** Whether this button may start its move right now */
	bool MayStart(const FMonsterFightStats& Stats, EMonsterMove Button) const;
	/** Something ended the move before its time. */
	void DropMove(const FMonsterFightStats* Stats);
	void BeFree();

	/** One bit for each button */
	uint32 Down = 0;
	/** This strike has had its hold, and may not hold again. */
	bool bHeld = false;
	bool bStop = false;
};

namespace KaijuRules
{
	/** The one function that decides every hit. Direction is where the victim goes, on the ground. */
	KAIJU_API FStrikeOutcome ResolveStrike(const FFighter& Attacker, const FFighter& Victim, const FMonsterStrike& Strike, double Speed, const FVector2D& Direction);

	/** Whether a strike reaches. ToVictim is from middle to middle, in metres; Facing is in degrees. */
	KAIJU_API bool Reaches(const FMonsterStrike& Strike, const FVector2D& ToVictim, double Facing, double VictimRadius);

	/** The same for a long body, from its tail end to its front: any part of it will do. */
	KAIJU_API bool ReachesBody(const FMonsterStrike& Strike, const FVector2D& ToTail, const FVector2D& ToFront, double Facing, double VictimRadius);

	/** Degrees between where a monster faces and a place seen from it: 0 is straight ahead, 180 behind. */
	KAIJU_API double OffFront(double Facing, const FVector2D& To);

	/** Share of its speed a monster keeps with a rival in its jaws. */
	KAIJU_API double DragShare(const FMonsterSpecial& Special, double Mass, double RivalMass);

	/** How much of the ultimate a hit fills, for whoever dealt it and for whoever took it. */
	KAIJU_API double UltimateGain(const FMonsterFightStats& Stats, double Damage, bool bDealt);
}
