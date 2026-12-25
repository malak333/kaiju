#pragma once

#include "Body/BodyMotion.h"
#include "Camera/CameraFade.h"
#include "Camera/CameraRules.h"
#include "Camera/PlayerCameraManager.h"
#include "Match/MatchShots.h"
#include "KaijuCameraManager.generated.h"

class AMonsterCharacter;

/** One per player, so split screen needs nothing extra. Only shows the fight: no rule may ever read it. */
UCLASS()
class KAIJU_API AKaijuCameraManager : public APlayerCameraManager
{
	GENERATED_BODY()

public:
	/** 0 to 1. Shakes die down by themselves, and a stronger one replaces a weaker one. */
	void Shake(double Strength);

	/** How it frames a monster in the part of the screen that this player has */
	FMonsterCameraStats Framing(const AMonsterCharacter& Monster) const;

	/** Whether a building is cut away for this player at the moment */
	bool SeesThrough(const AActor* Building) const { return Fade.FadeOf(Building) > 0.5; }

	/** The player's own setting, 0 to 1 */
	double ShakeShare = 1.0;

	/** For pictures: looks from another side and distance without changing how the player steers. */
	double TestYaw = 0.0;
	double TestDistance = 1.0;

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type Reason) override;
	virtual void UpdateViewTargetInternal(FTViewTarget& OutVT, float DeltaTime) override;

private:
	/** The part of the screen this player has: width over height */
	double Aspect() const;
	double GroundBelow(const AMonsterCharacter& Monster, const FVector& Camera) const;

	/** Degrees the camera looks down more than its player wants, to see over a rival who stands in front of the own monster */
	double LookOver(const AMonsterCharacter& Monster, const FVector& Camera, float DeltaTime);
	/** Makes room for heads and raised arms, of the own monster and of a rival who belongs in the picture. */
	void KeepWhole(const AMonsterCharacter& Monster, const AMonsterCharacter* Rival, const FVector& Camera, const FRotator& View, float DeltaTime);

	/** A rival the camera is inside of is not drawn for this player, or there would be nothing but the inside of a rock to see. */
	void HideAround(const AMonsterCharacter& Monster, const FVector& Camera);

	FCameraFade Fade;
	EMatchView Scene = EMatchView::Own;
	TWeakObjectPtr<const AMonsterCharacter> Following;
	/** What the camera follows: the monster's feet, but calmer while a rival swings it about. Centimetres, in the world. */
	FVector FeetToFollow(const AMonsterCharacter& Monster, float DeltaTime);
	/** 0 to 1: in a rival's grip */
	double Gripped = 0.0;
	FVector LastHolder = FVector::ZeroVector;
	/** Centimetres, in the world */
	FVector Pivot = FVector::ZeroVector;
	FVector LastFeet = FVector::ZeroVector;
	double Lift = 0.0;
	FHeadRoom Room;
	double Climb = 0.0;
	double Fov = 75.0;
	double Shaking = 0.0;
	double ShakeTime = 0.0;
	FBodySpring Jolt;
};
