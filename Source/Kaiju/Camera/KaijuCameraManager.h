#pragma once

#include "Camera/CameraFade.h"
#include "Camera/PlayerCameraManager.h"
#include "KaijuCameraManager.generated.h"

class AMonsterCharacter;

/** One per player, so split screen needs nothing extra. Only shows the fight: no rule may ever read it. */
UCLASS()
class KAIJU_API AKaijuCameraManager : public APlayerCameraManager
{
	GENERATED_BODY()

	/** 0 to 1. Shakes die down by themselves, and a stronger one replaces a weaker one. */
	void Shake(double Strength) { Shaking = FMath::Max(Shaking, FMath::Min(Strength, 1.0)); }

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type Reason) override;
	virtual void UpdateViewTargetInternal(FTViewTarget& OutVT, float DeltaTime) override;

private:
	double GroundBelow(const AMonsterCharacter& Monster, const FVector& Camera) const;

	FCameraFade Fade;
	TWeakObjectPtr<const AMonsterCharacter> Following;
	/** Centimetres, in the world */
	FVector Pivot = FVector::ZeroVector;
	FVector LastFeet = FVector::ZeroVector;
	double Lift = 0.0;
	double Fov = 75.0;
	double Shaking = 0.0;
	double ShakeTime = 0.0;
};
