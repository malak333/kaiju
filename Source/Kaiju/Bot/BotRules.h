#pragma once

#include "Rules/FightRules.h"
#include "BotRules.generated.h"

/** How good a player the computer is. It never gets more health or harder blows than a person would. */
USTRUCT(BlueprintType)
struct KAIJU_API FBotSkill
{
	GENERATED_BODY()

	/** Seconds until it sees what its rival does */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Reaction = 0.35f;

	/** Chance to take an opening it sees */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Bold = 0.7f;

	/** Seconds it catches its breath between attacks, on average */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Rest = 0.8f;

	/** Chance to answer a blow or a ram it sees coming */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Answers = 0.45f;

	/** Chance to get out from under a falling building */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Dodges = 0.65f;

	/** Chance to use the city: rubble, buildings that would fall on the rival */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Cunning = 0.5f;

	/** Metres it misjudges where its rival will be */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Misjudges = 8.f;

	/** Presses a second while pinned or held, once it has noticed */
	UPROPERTY(EditAnywhere, Category = "Bot")
	float Mashing = 5.f;
};

/** What can be seen of a monster. Metres, m/s, degrees and seconds. */
struct FBotBody
{
	FVector2D At = FVector2D::ZeroVector;
	FVector2D Velocity = FVector2D::ZeroVector;
	double Yaw = 0.0;
	EMonsterState State = EMonsterState::Free;
	/** The move it is busy with, if any */
	bool bBusy = false;
	EMoveKind Doing = EMoveKind::Blows;
	/** Winding up or landing something that hurts more than a light blow */
	bool bHeavy = false;
	/** Until its blow lands. Negative if none is on the way. */
	double ToBlow = -1.0;
	/** Its blow is over, and it only gets back to its feet */
	bool bSpent = false;
	/** How long it still can't answer, while it is open */
	double OpenFor = 0.0;
	int32 Gear = 0;
	double Health = 1.0;
	double Ultimate = 0.0;

	bool IsDown() const
	{
		return State == EMonsterState::Launched || State == EMonsterState::GettingUp || State == EMonsterState::Pinned || State == EMonsterState::Held || State == EMonsterState::Fallen;
	}
	/** Beaten, even if the last blow still carries it through the air */
	bool IsOut() const { return State == EMonsterState::Fallen || Health <= 0.0; }
	/** Can't answer for a moment, but can be hit */
	bool IsOpen() const { return State == EMonsterState::Staggered || State == EMonsterState::Pinned; }
	bool Does(EMoveKind Kind) const { return bBusy && Doing == Kind; }
};

/** How far a monster's blows go, from its middle, and how long they take. */
struct FBotReach
{
	double Light = 32.0;
	double Heavy = 34.0;
	double HeavyArc = 80.0;
	double HeavyWindUp = 0.9;
	double Grab = 32.0;
	double GrabWindUp = 0.5;
	/** How far a Pounce goes at the gear she is in, and a hop. 0 without one. */
	double Pounce = 0.0;
	double Hop = 0.0;
	/** How far ahead of its middle a rolling boulder hits */
	double Roll = 0.0;
	/** Its own size, for the rival: a blow lands on its nearest side. A wolf is much longer than she is wide. */
	double Radius = 9.0;
	double Front = 0.0;
	double Back = 0.0;
};

/** Directions it looks in for walls. The first is +X, the others follow at equal angles. */
inline constexpr int32 BotWays = 16;

/** Everything the brain is told. Places are in metres. */
struct FBotSight
{
	FBotBody Me;
	/** As it was a reaction time ago, but where it must be by now */
	FBotBody Rival;
	FBotReach MyReach;
	FBotReach RivalReach;
	/** Seconds until each of my buttons does something again */
	double Cooldowns[MonsterMoves] = {};
	/** No building stands between the two. */
	bool bClear = true;
	/** How much a wall is in the way in each direction: 0 with room to get away, 1 right in front of it */
	double Walls[BotWays] = {};

	/** A building comes down on me: which one, when, and the way out */
	uint32 DangerId = 0;
	double DangerIn = 0.0;
	FVector2D WayOut = FVector2D(1.0, 0.0);

	/** The nearest rubble worth eating */
	TOptional<FVector2D> Pile;
	/** A building in reach that would come down on the rival if hit from here */
	TOptional<FVector2D> Hammer;
	/** The nearest wall worth throwing someone at */
	TOptional<FVector2D> Wall;
	/** A place with a long straight run at the rival */
	TOptional<FVector2D> RunUp;
	/** Damaged buildings around me */
	int32 DamagedNear = 0;
};

/** What it does with the stick and the buttons. */
struct FBotOrders
{
	/** Where to go. Zero stick if not set. */
	TOptional<FVector2D> Goal;
	/** Straight there, without looking for a way round. */
	bool bStraight = false;
	bool bSprint = false;
	/** One bit for each button that is down */
	uint8 Buttons = 0;

	void Hold(EMonsterMove Move) { Buttons |= 1 << (int32)Move; }
	bool Holds(EMonsterMove Move) const { return (Buttons & (1 << (int32)Move)) != 0; }
};

enum class EBotPlan : uint8
{
	/** Close in */
	Approach,
	/** Golem: walk to a pile and eat it */
	Rebuild,
	/** Golem: knock a building over onto the rival */
	Hammer,
	/** Golem: curled up, and at the rival */
	Roll,
	/** Fenrir: get far enough away to build speed */
	RunUp,
	/** Fenrir: at the rival, as fast as she can */
	Charge,
	/** Fenrir: a few bites from the side, and gone */
	Bite,
	/** Holding a guard until the blow is over */
	Guard,
	/** Out of the way */
	Evade
};

/** What the bot remembers from one thought to the next. */
struct KAIJU_API FBotMind
{
	explicit FBotMind(int32 Seed = 1) : Random(Seed) {}

	FRandomStream Random;
	EBotPlan Plan = EBotPlan::Approach;
	double PlanFor = 0.0;
	double Resting = 0.0;
	FVector2D EvadeTo = FVector2D::ZeroVector;

	/** The falling building it last made up its mind about, and what it decided */
	uint32 KnownDanger = 0;
	bool bDodgesIt = false;
	/** The same for the blow that is on its way */
	bool bBlowSeen = false;

	/** The button it is pressing, for how long still, and how long until the next one may follow */
	TOptional<EMonsterMove> Pressing;
	double PressFor = 0.0;
	double NextPress = 0.0;
	int32 Bites = 0;
	double NextChance = 0.0;
	/** Its health when it last looked, how long ago something hurt it, and whether it had enough of that */
	double HealthThen = 1.0;
	double HurtAgo = 100.0;
	bool bHadEnough = false;
	/** Fenrir: for how long still she stays out of reach of his fists, and leaps at him from afar instead */
	double Wary = 0.0;
	/** Fenrir: how long the fist that she has looked at is still on its way, and how long she is still on her way past it */
	double JabSeen = 0.0;
	double SlipsFor = 0.0;
	/** The same for a boulder: whether she has seen it coming, and gets out of its way */
	bool bBoulderSeen = false;
	bool bDodgesBoulder = false;
	/** How long it has been pinned or held */
	double CaughtFor = 0.0;
	/** How wrong its eye is at the moment, -1 to 1, and for how long still */
	double Wrong = 0.0;
	double WrongFor = 0.0;
	/** Golem: she may be in his hands. */
	double ThrowFor = 0.0;

	/** A button that did nothing is left alone for a while: not every monster can do everything at any time. */
	double Tried[MonsterMoves] = {};
	double Useless[MonsterMoves] = {};
};

namespace KaijuBot
{
	/** The computer's levels, both ends included, and the one for somebody who hasn't chosen yet */
	inline constexpr int32 Easiest = 1;
	inline constexpr int32 Hardest = 10;
	inline constexpr int32 Usual = 5;

	/** One plain word for a level. Two levels share each. */
	KAIJU_API const TCHAR* LevelWord(int32 Level);

	/** A skill on the way from one to another: every number by the same share. */
	KAIJU_API FBotSkill Blend(const FBotSkill& From, const FBotSkill& To, float Share);

	/** Every thought takes this long, at any frame rate. */
	inline constexpr double ThinkStep = 0.05;

	/** One thought. bGolem picks the way it fights. */
	KAIJU_API FBotOrders Think(const FBotSkill& Skill, FBotMind& Mind, const FBotSight& Sight, bool bGolem);

	/** Metres from a place to the nearest side of a body with its middle somewhere */
	KAIJU_API double GapTo(const FBotReach& Size, const FVector2D& Middle, double Yaw, const FVector2D& From);

	/** Whether a blow started now would still reach the rival when it lands. */
	KAIJU_API bool WouldLand(const FBotSight& Sight, double Reach, double Arc, double After, double Misjudged);
}
