#pragma once

#include "Bot/BotRules.h"
#include "GameFramework/SaveGame.h"
#include "Monster/MonsterData.h"
#include "KaijuSave.generated.h"

UENUM()
enum class EKaijuOpponent : uint8 { Computer, SecondPlayer };

/** What was picked on the title screen. */
USTRUCT()
struct FKaijuChoice
{
	GENERATED_BODY()

	/** The first player's. The other one gets the other. */
	UPROPERTY()
	EMonsterKind Monster = EMonsterKind::Golem;

	UPROPERTY()
	EKaijuOpponent Opponent = EKaijuOpponent::Computer;

	/** The computer's level, 1 to 10 */
	UPROPERTY()
	int32 Difficulty = KaijuBot::Usual;
};

/** What the game remembers from one day to the next. */
UCLASS()
class KAIJU_API UKaijuSave : public USaveGame
{
	GENERATED_BODY()

public:
	UPROPERTY()
	FKaijuChoice Choice;

	/** Fights finished so far. The first few come with a reminder of the buttons. */
	UPROPERTY()
	int32 Fights = 0;

	UPROPERTY()
	bool bInvertLook = false;

	/** Times the usual speed */
	UPROPERTY()
	float LookSpeed = 1.f;

	/** 0 to 1 */
	UPROPERTY()
	float Volume = 0.8f;

	UPROPERTY()
	float Shake = 1.f;

	UPROPERTY()
	bool bVibration = true;

	/** The most of the screen's own resolution that is drawn, 0.5 to 1. It goes lower by itself where that keeps the game smooth. */
	UPROPERTY()
	float Sharpness = 0.85f;

	/** Kept here and not only by the engine, because Scripts/Play.bat opens a window every time. */
	UPROPERTY()
	bool bFullScreen = false;
};
