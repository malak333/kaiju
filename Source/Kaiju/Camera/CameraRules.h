#pragma once

#include "CoreMinimal.h"
#include "CameraRules.generated.h"

/** The low camera behind a monster. Metres, degrees and seconds. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterCameraStats
{
	GENERATED_BODY()

	/** Height above the feet: about the monster's knee, so it always looks up at it. */
	UPROPERTY(EditAnywhere, Category = "Framing")
	float KneeHeight = 12.5f;

	UPROPERTY(EditAnywhere, Category = "Framing")
	float Distance = 80.f;

	/** Up is positive. */
	UPROPERTY(EditAnywhere, Category = "Framing")
	float RestPitch = 8.f;

	UPROPERTY(EditAnywhere, Category = "Framing")
	float PitchMin = -25.f;

	UPROPERTY(EditAnywhere, Category = "Framing")
	float PitchMax = 35.f;

	/** How quickly the camera catches up, per second. At a steady speed it trails by speed / rate. */
	UPROPERTY(EditAnywhere, Category = "Lag")
	float LagRate = 4.f;

	UPROPERTY(EditAnywhere, Category = "Lag")
	float LagRateUp = 3.f;

	UPROPERTY(EditAnywhere, Category = "Lag")
	float LagMax = 10.f;

	/** Horizontal, on a 16:9 screen. */
	UPROPERTY(EditAnywhere, Category = "Speed")
	float FieldOfView = 75.f;

	/** Degrees added at FullSpeed. */
	UPROPERTY(EditAnywhere, Category = "Speed")
	float Widen = 8.f;

	/** m/s */
	UPROPERTY(EditAnywhere, Category = "Speed")
	float FullSpeed = 25.f;

	UPROPERTY(EditAnywhere, Category = "Speed")
	float WidenRate = 2.5f;

	/** How much the camera closes in as the view widens: 1 keeps the monster as big on screen, 0 lets it shrink. */
	UPROPERTY(EditAnywhere, Category = "Speed")
	float KeepSize = 0.7f;
};

namespace KaijuCamera
{
	/** Follows a target that moved steadily from From to To during the frame. Gives the same path at any frame rate. */
	KAIJU_API double Follow(double Current, double From, double To, double Rate, double Dt);

	/** Where the view heads for at a speed in m/s. */
	KAIJU_API double WantedFieldOfView(const FMonsterCameraStats& Stats, double Speed);

	/** Camera position relative to the monster's feet, in metres. */
	KAIJU_API FVector Offset(const FMonsterCameraStats& Stats, double Yaw, double Pitch, double FieldOfView);
}
