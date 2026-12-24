#pragma once

#include "Camera/CameraRules.h"
#include "Engine/DataAsset.h"
#include "Rules/FightRules.h"
#include "Rules/MoveRules.h"
#include "MonsterData.generated.h"

UENUM(BlueprintType)
enum class EMonsterKind : uint8
{
	Golem,
	Fenrir
};

/** One gray box of a stand-in body. Metres, from the middle of the feet, x forward. */
USTRUCT(BlueprintType)
struct FMonsterBox
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, Category = "Box")
	FVector Center = FVector::ZeroVector;

	UPROPERTY(EditAnywhere, Category = "Box")
	FVector Size = FVector::OneVector;
};

/** Every number of one monster. Tune here; the rules read it and never hold numbers of their own. */
UCLASS(BlueprintType)
class KAIJU_API UMonsterData : public UDataAsset
{
	GENERATED_BODY()

public:
	UPROPERTY(EditAnywhere, Category = "Monster")
	FText DisplayName;

	/** Metres */
	UPROPERTY(EditAnywhere, Category = "Body")
	float Height = 50.f;

	/** Metres. The upright capsule that walks; it is narrower than the body. */
	UPROPERTY(EditAnywhere, Category = "Body")
	float Radius = 9.f;

	/** Fenrir is 1. */
	UPROPERTY(EditAnywhere, Category = "Body")
	float Mass = 3.f;

	UPROPERTY(EditAnywhere, Category = "Body")
	float Health = 4800.f;

	/** Metres it can step up without climbing. */
	UPROPERTY(EditAnywhere, Category = "Body")
	float StepHeight = 6.f;

	/** Times real gravity. The same for every monster: weight belongs in the launch rule. */
	UPROPERTY(EditAnywhere, Category = "Body")
	float Gravity = 2.5f;

	UPROPERTY(EditAnywhere, Category = "Body")
	TArray<FMonsterBox> Boxes;

	UPROPERTY(EditAnywhere, Category = "Body")
	FLinearColor Color = FLinearColor::Gray;

	UPROPERTY(EditAnywhere, Category = "Movement", meta = (ShowOnlyInnerProperties))
	FMonsterMoveStats Move;

	UPROPERTY(EditAnywhere, Category = "Fight", meta = (ShowOnlyInnerProperties))
	FMonsterFightStats Fight;

	UPROPERTY(EditAnywhere, Category = "Camera", meta = (ShowOnlyInnerProperties))
	FMonsterCameraStats Camera;

	/** Overwrites this asset with the build plan's starting numbers. */
	UFUNCTION(BlueprintCallable, Category = "Monster")
	void FillStartingNumbers(EMonsterKind Kind);

	/** Starting numbers without an asset, for tests. */
	static UMonsterData* MakeStarting(EMonsterKind Kind);
};
