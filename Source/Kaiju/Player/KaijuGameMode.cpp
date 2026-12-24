#include "Player/KaijuGameMode.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerStart.h"
#include "Kaiju.h"
#include "Monster/MonsterCharacter.h"
#include "Player/KaijuHUD.h"
#include "Player/KaijuPlayerController.h"

namespace
{
	constexpr int32 MonsterCount = 2;

	FString KindName(EMonsterKind Kind)
	{
		return StaticEnum<EMonsterKind>()->GetNameStringByValue((int64)Kind);
	}
}

AKaijuGameMode::AKaijuGameMode()
{
	DefaultPawnClass = AMonsterCharacter::StaticClass();
	PlayerControllerClass = AKaijuPlayerController::StaticClass();
	HUDClass = AKaijuHUD::StaticClass();
}

void AKaijuGameMode::StartPlay()
{
	Super::StartPlay();
	// Whoever has no player yet still stands in the arena, to be hit and to be compared with.
	while (MonstersSpawned < MonsterCount)
	{
		const EMonsterKind Kind = (EMonsterKind)MonstersSpawned;
		const AActor* Start = FindStart(Kind);
		if (!Start || !SpawnMonster(Kind, Start->GetActorTransform()))
		{
			UE_LOG(LogKaiju, Warning, TEXT("No place for %s in this map"), *KindName(Kind));
			return;
		}
	}
}

AActor* AKaijuGameMode::ChoosePlayerStart_Implementation(AController* Player)
{
	AActor* Start = MonstersSpawned < MonsterCount ? FindStart((EMonsterKind)MonstersSpawned) : nullptr;
	return Start ? Start : Super::ChoosePlayerStart_Implementation(Player);
}

void AKaijuGameMode::FinishRestartPlayer(AController* NewPlayer, const FRotator& StartRotation)
{
	// The engine looks level along the player start, after the monster was already taken over.
	Super::FinishRestartPlayer(NewPlayer, StartRotation);
	if (AKaijuPlayerController* Player = Cast<AKaijuPlayerController>(NewPlayer))
	{
		Player->LookAhead();
	}
}

APawn* AKaijuGameMode::SpawnDefaultPawnAtTransform_Implementation(AController* NewPlayer, const FTransform& SpawnTransform)
{
	return MonstersSpawned < MonsterCount ? SpawnMonster((EMonsterKind)MonstersSpawned, SpawnTransform) : nullptr;
}

APawn* AKaijuGameMode::SpawnMonster(EMonsterKind Kind, const FTransform& Start)
{
	AMonsterCharacter* Monster = AMonsterCharacter::SpawnStanding(*GetWorld(), *LoadData(Kind), Start.GetLocation(), Start.Rotator().Yaw);
	MonstersSpawned += Monster ? 1 : 0;
	return Monster;
}

AActor* AKaijuGameMode::FindStart(EMonsterKind Kind) const
{
	const FName Tag(*KindName(Kind));
	for (TActorIterator<APlayerStart> It(GetWorld()); It; ++It)
	{
		if (It->PlayerStartTag == Tag)
		{
			return *It;
		}
	}
	return nullptr;
}

UMonsterData* AKaijuGameMode::LoadData(EMonsterKind Kind) const
{
	const FString Name = TEXT("DA_") + KindName(Kind);
	if (UMonsterData* Data = LoadObject<UMonsterData>(nullptr, *FString::Printf(TEXT("/Game/Monsters/%s.%s"), *Name, *Name)))
	{
		return Data;
	}
	UE_LOG(LogKaiju, Error, TEXT("%s is missing, using the starting numbers. Run Scripts/make_content.py."), *Name);
	return UMonsterData::MakeStarting(Kind);
}
