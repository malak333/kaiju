#pragma once

#include "Body/PoseRules.h"
#include "Camera/CameraRules.h"
#include "Effects/DustBurst.h"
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

class USkeletalMesh;
class USoundBase;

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

	/** Metres from its middle to its chest and to its hindquarters. Other monsters can't come closer than these and Radius. */
	UPROPERTY(EditAnywhere, Category = "Body")
	float Front = 0.f;

	UPROPERTY(EditAnywhere, Category = "Body")
	float Back = 0.f;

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

	/** Any mesh works whose bones carry the names used below. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Look")
	TObjectPtr<USkeletalMesh> Mesh;

	UPROPERTY(EditAnywhere, Category = "Look", meta = (ShowOnlyInnerProperties))
	FMonsterBodyStats Body;

	UPROPERTY(EditAnywhere, Category = "Footsteps")
	FDustBurst StepDust;

	/** 0 to 1, at full speed */
	UPROPERTY(EditAnywhere, Category = "Footsteps")
	float StepShake = 0.5f;

	UPROPERTY(EditAnywhere, Category = "Footsteps")
	float StepVolume = 1.f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> StepSounds;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> LightSounds;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Sound")
	TArray<TObjectPtr<USoundBase>> HeavySounds;

	UPROPERTY(EditAnywhere, Category = "Movement", meta = (ShowOnlyInnerProperties))
	FMonsterMoveStats Move;

	UPROPERTY(EditAnywhere, Category = "Fight", meta = (ShowOnlyInnerProperties))
	FMonsterFightStats Fight;

	UPROPERTY(EditAnywhere, Category = "Camera", meta = (ShowOnlyInnerProperties))
	FMonsterCameraStats Camera;

	/** The joints this body was designed around, for when there is no mesh. */
	FMonsterRig MakeRig() const;

	/** Overwrites the numbers with the build plan's starting ones. The mesh and the sounds stay. */
	UFUNCTION(BlueprintCallable, Category = "Monster")
	void FillStartingNumbers(EMonsterKind Kind);

	/** Starting numbers without an asset, for tests. */
	static UMonsterData* MakeStarting(EMonsterKind Kind);

private:
	UPROPERTY()
	EMonsterKind RigKind = EMonsterKind::Golem;
};
