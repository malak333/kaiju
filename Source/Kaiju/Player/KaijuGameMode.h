#pragma once

#include "GameFramework/GameModeBase.h"
#include "Match/KaijuSession.h"
#include "Monster/MonsterData.h"
#include "KaijuGameMode.generated.h"

class AMonsterCharacter;
class UKaijuViewport;
enum class EMatchEvent : uint8;

/**
 * Puts Golem at the player start tagged Golem and Fenrir at the one tagged Fenrir, and hands them to whoever plays them. How a
 * level starts, with the title screen, a fight or free play, is decided by UKaijuSession::DecideStart.
 */
UCLASS()
class KAIJU_API AKaijuGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	AKaijuGameMode();

	virtual void InitGame(const FString& MapName, const FString& Options, FString& ErrorMessage) override;
	virtual void StartPlay() override;
	virtual void HandleStartingNewPlayer_Implementation(APlayerController* NewPlayer) override;
	virtual AActor* ChoosePlayerStart_Implementation(AController* Player) override;
	virtual void FinishRestartPlayer(AController* NewPlayer, const FRotator& StartRotation) override;
	virtual APawn* SpawnDefaultPawnAtTransform_Implementation(AController* NewPlayer, const FTransform& SpawnTransform) override;

	/** Gives everyone their monster and starts the match with what was chosen. */
	void StartFight();

private:
	/** The second player still has to join with a controller. */
	bool NeedsSecond(UKaijuViewport& Screen) const;
	AActor* FindStart(EMonsterKind Kind) const;
	UMonsterData* LoadData(EMonsterKind Kind) const;
	AMonsterCharacter* SpawnMonster(EMonsterKind Kind, const FTransform& Where);
	/** The first picture is a monster as big as the screen. Without its textures it would be a lump of clay for a second. */
	void WaitForTextures() const;
	void Hear(EMatchEvent What, const AMonsterCharacter* Who);
	/** One line in Saved/Logs/Matches.csv and one in the log */
	void Write() const;
	void EndOfBots();

	/** Players get the monsters in this order. */
	int32 MonstersSpawned = 0;
	EKaijuStart Start = EKaijuStart::FreePlay;
	bool bWritten = false;
};
