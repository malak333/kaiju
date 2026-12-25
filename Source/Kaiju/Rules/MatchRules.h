#pragma once

#include "CoreMinimal.h"
#include "MatchRules.generated.h"

enum class EMatchPhase : uint8 { Waiting, Intro, Fight, Over, Result };

/** What happens in a match, for whoever shows it. */
enum class EMatchEvent : uint8
{
	IntroStarts,
	FightStarts,
	StormWarning,
	/** From now on a knockout ends the match. */
	FinalFall,
	/** Someone is out of health, but will get up again */
	Falls,
	Rises,
	/** Out of health for good */
	KnockedOut,
	/** The match is decided. Nobody is named when it is a draw. */
	Decided,
	ResultShown
};

/** Seconds, and shares of full health. */
USTRUCT(BlueprintType)
struct KAIJU_API FMatchStats
{
	GENERATED_BODY()

	/** Both monsters are shown, and nobody can move yet. */
	UPROPERTY(EditAnywhere, Category = "Match")
	float IntroTime = 4.4f;

	UPROPERTY(EditAnywhere, Category = "Match")
	float StormWarningAt = 75.f;

	/** 3:33. Before it nobody is out for good. */
	UPROPERTY(EditAnywhere, Category = "Match")
	float FinalFallAt = 213.f;

	UPROPERTY(EditAnywhere, Category = "Falls")
	float LieTime = 3.f;

	/** After a last blow that sent it flying it lies at least this long where it came to rest, before it rises or the result is shown. */
	UPROPERTY(EditAnywhere, Category = "Falls")
	float RestTime = 1.2f;

	/** Health it rises with after its first fall, its second, and so on. The last entry counts for all after it. */
	UPROPERTY(EditAnywhere, Category = "Falls")
	TArray<float> RiseShares = { 0.25f };

	/** Two final knockouts this close together are one double knockout. */
	UPROPERTY(EditAnywhere, Category = "End")
	float SameMoment = 0.1f;

	/** Shares of full health. Closer than this, a double knockout is a draw. */
	UPROPERTY(EditAnywhere, Category = "End")
	float EvenWithin = 0.02f;

	UPROPERTY(EditAnywhere, Category = "End")
	float SlowSpeed = 0.35f;

	/** Of the player's own time, not of the slowed world's */
	UPROPERTY(EditAnywhere, Category = "End")
	float SlowTime = 1.2f;

	UPROPERTY(EditAnywhere, Category = "End")
	float ResultAfter = 4.f;

	/** How dark the storm is, 0 to 1, at a time on the match clock. */
	double Storm(double Clock) const;
	double RiseShare(int32 Falls) const;
};

struct FMatchNews
{
	EMatchEvent What = EMatchEvent::IntroStarts;
	/** 0 or 1, or nobody */
	int32 Who = INDEX_NONE;
	/** For Rises: how much health it gets up with */
	double HealthShare = 0.0;
};

struct FMatchFighter
{
	/** Fallen, and about to rise */
	bool bDown = false;
	double DownFor = 0.0;
	/** Still flying, or sliding along the street. Whoever watches the monster says so. */
	bool bThrown = false;
	double RestsFor = 0.0;
	/** Knocked out for good */
	bool bOut = false;
	/** When it fell before the final fall, on the match clock */
	TArray<double> Falls;
	/** All the health it lost in this match, whatever took it. In shares of its full health, or the one with more of it would always lose. */
	double Suffered = 0.0;
};

/**
 * One match between two monsters: a short intro, a clock that counts up, falls that don't end it before 3:33, and a knockout
 * that does. A double knockout before 3:33 is two falls, so both rise. After 3:33 whoever lost the smaller share of health in the
 * whole match wins it, and if that is even, too, it is a draw.
 */
struct KAIJU_API FMatch
{
	EMatchPhase Phase = EMatchPhase::Waiting;
	/** Seconds in this phase */
	double Time = 0.0;
	/** Seconds of fight */
	double Clock = 0.0;
	FMatchFighter Fighters[2];
	/** Nobody in a draw */
	int32 Winner = INDEX_NONE;
	bool bDoubleKnockout = false;

	void Begin(const FMatchStats& Stats, TArray<FMatchNews>& News);
	/** Empty says who has no health left. News comes in the order it has to be acted on. */
	void Advance(const FMatchStats& Stats, const bool (&Empty)[2], double Dt, TArray<FMatchNews>& News);

	bool IsFinal(const FMatchStats& Stats) const { return Clock >= Stats.FinalFallAt; }

private:
	void Go(EMatchPhase To) { Phase = To; Time = 0.0; }
	void Decide(const FMatchStats& Stats, TArray<FMatchNews>& News);
	/** Whoever is down has lain still for a moment. Nobody waits forever for that. */
	bool HasSettled(const FMatchStats& Stats, const FMatchFighter& One, double Since) const;

	/** Seconds since the first final knockout */
	double OutFor = 0.0;
};
