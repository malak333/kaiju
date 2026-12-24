#pragma once

#include "Match/KaijuMatchData.h"
#include "Match/MatchShots.h"
#include "Monster/MonsterData.h"
#include "Subsystems/WorldSubsystem.h"
#include "KaijuMatchSubsystem.generated.h"

class ADestructibleBuilding;
class AMonsterCharacter;
struct FCityEvent;

/** What one monster did in a match. Metres. */
struct FMatchTally
{
	double DamageDealt = 0.0;
	int32 Buildings = 0;
	/** How far it threw its rival at best */
	double LongestThrow = 0.0;
};

/** Who is the monster it happened to, or that won. Null if it is about nobody. */
DECLARE_MULTICAST_DELEGATE_TwoParams(FKaijuMatchEvent, EMatchEvent, const AMonsterCharacter* /*Who*/);

/**
 * Runs the match between the two monsters of a level: the clock, falls, the final knockout, and the count of what everyone did.
 * FMatch decides, this carries it out. Without a match it does nothing, and there is no storm.
 */
UCLASS()
class KAIJU_API UKaijuMatchSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	virtual void OnWorldBeginPlay(UWorld& World) override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** The monsters of this level, before and during a match. */
	void SetMonster(EMonsterKind Kind, AMonsterCharacter* Monster);
	AMonsterCharacter* GetMonster(EMonsterKind Kind) const { return Sides[(int32)Kind].Monster.Get(); }
	AMonsterCharacter* RivalOf(const AMonsterCharacter* Monster) const;
	/** Both stand still, for the screens before a match. */
	void Halt(bool bHalted);

	/** Starts with the intro. */
	void Begin();

	const FMatch& GetMatch() const { return Match; }
	const UKaijuMatchData& GetData() const { return *Data; }
	const FMatchTally& GetTally(EMonsterKind Kind) const { return Sides[(int32)Kind].Tally; }
	AMonsterCharacter* GetWinner() const { return Match.Winner == INDEX_NONE ? nullptr : Sides[Match.Winner].Monster.Get(); }
	bool IsFighting() const { return Match.Phase == EMatchPhase::Fight; }
	/** Seconds of fight */
	double GetClock() const { return Match.Clock; }

	/** How dark the storm is: 0 at the start of a match, 1 from 3:33 on. */
	double GetStorm() const { return Data ? Data->Rules.Storm(Match.Clock) : 0.0; }

	FKaijuMatchEvent OnMatchEvent;

	/** The title screen looks at the city, and a menu at the monster it is about. A match changes the view by itself. */
	void Show(EMatchView View);
	const FMatchShots& GetShots() const { return Shots; }
	/** Whether players look at their own monsters right now, and otherwise how black the picture is. */
	bool IsOwnView() const;
	float GetFade() const;

	/** One sound for everyone, wherever they look. */
	void Play(USoundBase* Sound, float Volume = 1.f) const;

	/** For pictures and tests: jumps to a time on the clock. */
	void SetClock(double Clock) { Match.Clock = FMath::Max(0.0, Clock); }

private:
	struct FSide
	{
		TWeakObjectPtr<AMonsterCharacter> Monster;
		FMatchTally Tally;
		double LastHealth = 0.0;
		bool bFlying = false;
		FVector2D ThrownFrom = FVector2D::ZeroVector;
	};

	void Carry(const FMatchNews& News);
	void Watch(int32 Side);
	void Hear(const FCityEvent& News);
	/** Who brought a building down: whoever stands nearest, or whoever threw them there. */
	int32 CulpritOf(const ADestructibleBuilding& Building) const;
	void SetSlow(bool bSlow);

	UPROPERTY()
	TObjectPtr<UKaijuMatchData> Data;

	FMatch Match;
	FMatchShots Shots;
	FSide Sides[2];
	TArray<FMatchNews> News;
	/** Buildings that are down, and who did it */
	TMap<TWeakObjectPtr<const ADestructibleBuilding>, int32> Down;
	/** Of the player's own time */
	double SlowLeft = 0.0;
	double CountedTo = 0.0;
};
