#pragma once

#include "Match/KaijuSave.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "KaijuSession.generated.h"

/** What a level does once it is loaded. */
enum class EKaijuStart : uint8
{
	/** The title screen, over the live city */
	Title,
	/** Straight to choosing monsters */
	Choose,
	/** Straight into a fight with the last choice */
	Fight,
	/** No match at all: both monsters stand there and can be tried out. */
	FreePlay
};

/** Lives as long as the game runs, so it carries a choice from one level load to the next. */
UCLASS()
class KAIJU_API UKaijuSession : public UGameInstanceSubsystem
{
	GENERATED_BODY()

public:
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;

	/**
	 * The one place that decides how a level starts. In this order:
	 * 1. What the game itself asked for before it loaded the level: a rematch, or choosing again.
	 * 2. ?Fight, ?Title or ?Free in the map's address.
	 * 3. -KaijuBots=Normal,Normal  the computer against itself; -KaijuFights=20 that many, then it quits. -KaijuSeed=1
	 *    -KaijuFight=Golem,Computer,Hard  or  -KaijuFight=Fenrir,Player   straight into a fight. -KaijuTitle for the title screen.
	 * 4. Kaiju commands in -ExecCmds, as in Scripts/shoot.sh and record.sh, and no switch: free play.
	 * 5. Otherwise the title screen.
	 */
	EKaijuStart DecideStart(const FString& Options);

	const FKaijuChoice& GetChoice() const { return Save->Choice; }
	FKaijuChoice& ChangeChoice() { return Save->Choice; }
	UKaijuSave& GetSave() { return *Save; }
	const UKaijuSave& GetSave() const { return *Save; }
	void Store();

	/** The same monsters in a fresh city. */
	void FightAgain();
	void ChooseAgain();

	/** Whether each player's view keeps the rival in the picture. Remembered as long as the game runs. */
	bool bLockOn[2] = { true, true };

	/** Both monsters belong to the computer: Golem's level first, then Fenrir's. */
	bool AreBots() const { return bBots; }
	EBotLevel BotLevel(EMonsterKind Kind) const { return Bots[(int32)Kind]; }
	int32 GetSeed() const { return Seed; }
	/** One fight of a row of fights is over. True if that was the last. */
	bool CountFight();

private:
	void Reload();
	/** The next level needs all of it again, and reading it anew takes longer than everything else about a level. */
	void KeepLoaded();

	UPROPERTY()
	TObjectPtr<UKaijuSave> Save;
	UPROPERTY()
	TArray<TObjectPtr<UObject>> Kept;

	TOptional<EKaijuStart> Asked;
	/** Command-line switches count for the first level, except the ones for rows of fights. */
	bool bStarted = false;
	bool bBots = false;
	/** Set by a switch. Nothing that a test chose is remembered. */
	bool bKeepSave = true;
	EBotLevel Bots[2] = { EBotLevel::Normal, EBotLevel::Normal };
	int32 FightsLeft = 1;
	int32 Seed = 1;
};
