#pragma once

#include "GameFramework/GameModeBase.h"
#include "Monster/MonsterData.h"
#include "KaijuGameMode.generated.h"

/** Puts Golem at the player start tagged Golem and Fenrir at the one tagged Fenrir. */
UCLASS()
class KAIJU_API AKaijuGameMode : public AGameModeBase
{
	GENERATED_BODY()

public:
	AKaijuGameMode();

	virtual void StartPlay() override;
	virtual AActor* ChoosePlayerStart_Implementation(AController* Player) override;
	virtual void FinishRestartPlayer(AController* NewPlayer, const FRotator& StartRotation) override;
	virtual APawn* SpawnDefaultPawnAtTransform_Implementation(AController* NewPlayer, const FTransform& SpawnTransform) override;

private:
	AActor* FindStart(EMonsterKind Kind) const;
	UMonsterData* LoadData(EMonsterKind Kind) const;
	APawn* SpawnMonster(EMonsterKind Kind, const FTransform& Start);

	/** Players get the monsters in this order. */
	int32 MonstersSpawned = 0;
};
