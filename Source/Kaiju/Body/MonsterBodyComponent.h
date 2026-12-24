#pragma once

#include "Body/BodyMotion.h"
#include "Components/PoseableMeshComponent.h"
#include "MonsterBodyComponent.generated.h"

class UMonsterData;

/** The visible monster. It follows the movement and the fight, and tells the effects when a foot lands. It decides nothing. */
UCLASS()
class KAIJU_API UMonsterBodyComponent : public UPoseableMeshComponent
{
	GENERATED_BODY()

public:
	UMonsterBodyComponent(const FObjectInitializer& ObjectInitializer);

	void ApplyData(const UMonsterData& InData);
	const FBodyMotion& GetMotion() const { return Motion; }

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* TickFunction) override;

private:
	FBodyInput Look() const;
	void ShowPose();

	UPROPERTY()
	TObjectPtr<const UMonsterData> Data;

	FBodyMotion Motion;
	/** For each bone of the mesh, its place in the rig and its turn at rest */
	TArray<FQuat> RestTurns;
	/** How long the monster had lived at the last frame, without its hit pauses */
	double LastLived = 0.0;
	double LastYaw = 0.0;
	bool bStarted = false;
};
