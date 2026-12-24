#pragma once

#include "Bot/BotRules.h"
#include "Engine/DataAsset.h"
#include "Rules/MatchRules.h"
#include "KaijuMatchData.generated.h"

class USoundBase;

/** Every number of a match and of the computer opponent, and the sounds of both and of the menus. */
UCLASS(BlueprintType)
class KAIJU_API UKaijuMatchData : public UDataAsset
{
	GENERATED_BODY()

public:
	UKaijuMatchData();

	/** The asset if there is one, otherwise the starting numbers. */
	static UKaijuMatchData* Load(UObject* Outer);

	UPROPERTY(EditAnywhere, Category = "Match", meta = (ShowOnlyInnerProperties))
	FMatchStats Rules;

	UPROPERTY(EditAnywhere, Category = "Bots")
	FBotSkill Easy;

	UPROPERTY(EditAnywhere, Category = "Bots")
	FBotSkill Normal;

	UPROPERTY(EditAnywhere, Category = "Bots")
	FBotSkill Hard;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> Bell;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> Count;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> Fight;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> Thunder;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> Falls;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> KnockedOut;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> UltimateReady;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> MenuMove;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> MenuChoose;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TObjectPtr<USoundBase> MenuBack;

	const FBotSkill& Skill(EBotLevel Level) const { return Level == EBotLevel::Easy ? Easy : Level == EBotLevel::Normal ? Normal : Hard; }
};
