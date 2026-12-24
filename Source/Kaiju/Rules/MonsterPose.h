#pragma once

#include "CoreMinimal.h"
#include "MonsterPose.generated.h"

/** A pose to blend towards. Bones it doesn't name keep what the walk gives them. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterPose
{
	GENERATED_BODY()

	/** Turns each bone about its joint, away from how the body stands at rest: pitch lifts what points forward, yaw turns right, roll tips right. */
	UPROPERTY(EditAnywhere, Category = "Pose")
	TMap<FName, FRotator> Bones;

	/** Moves the hips, in metres: forward, right, up. */
	UPROPERTY(EditAnywhere, Category = "Pose")
	FVector Shift = FVector::ZeroVector;
};
