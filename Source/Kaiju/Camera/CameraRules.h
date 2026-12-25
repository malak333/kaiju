#pragma once

#include "CoreMinimal.h"
#include "CameraRules.generated.h"

/** Turns the camera so that the rival stays in the picture, a little beside the own monster. Metres, degrees and seconds. */
USTRUCT(BlueprintType)
struct KAIJU_API FLockOnStats
{
	GENERATED_BODY()

	/** Where the rival is seen, from the middle of the picture: beside the own monster, not behind it */
	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float Aside = 17.f;

	/** The most the view turns past the line to the rival, for when it is close */
	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float MostAside = 80.f;

	/** Closer than Near it leaves the view alone, and from Far on it has its full strength. */
	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float Near = 5.f;

	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float Far = 16.f;

	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float Rate = 3.2f;

	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float FastestTurn = 120.f;

	/** Share of its strength while one of the two is flying */
	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float InFlight = 0.45f;

	/** After the player last moved the view it waits, and then comes back softly. */
	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float Waits = 0.5f;

	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float ComesBack = 1.2f;

	/** Degrees the view may stay tilted up or down from its rest. Any further, and the rival is out of the picture, or half out. */
	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float LookUp = 8.f;

	UPROPERTY(EditAnywhere, Category = "Lock-on")
	float LookDown = 16.f;
};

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

	UPROPERTY(EditAnywhere, Category = "Lock-on", meta = (ShowOnlyInnerProperties))
	FLockOnStats LockOn;
};

/** What a camera gives so that a body stays in the picture */
struct FHeadRoom
{
	/** Degrees up, and metres back */
	double Tilt = 0.0;
	double Back = 0.0;
};

namespace KaijuCamera
{
	/** Follows a target that moved steadily from From to To during the frame. Gives the same path at any frame rate. */
	KAIJU_API double Follow(double Current, double From, double To, double Rate, double Dt);

	/** Where the view heads for at a speed in m/s. */
	KAIJU_API double WantedFieldOfView(const FMonsterCameraStats& Stats, double Speed);

	/**
	 * The same picture for a part of the screen, Aspect being its width over its height. A narrower one shows less to the sides
	 * and more above and below, from a little further away, and the rival stands closer to its middle.
	 */
	KAIJU_API FMonsterCameraStats Fit(const FMonsterCameraStats& Stats, double Aspect);

	/**
	 * The view's new yaw. ToRival goes from the own monster to the other one. Untouched is how long ago the player last turned
	 * the view. Behind is how far the camera stands behind its monster.
	 */
	KAIJU_API double LockOn(const FLockOnStats& Stats, double Yaw, const FVector2D& ToRival, double Behind, double Untouched, bool bFlying, double Dt);

	/** The view's new pitch: one that is tilted too far to show the rival comes back. */
	KAIJU_API double Level(const FMonsterCameraStats& Stats, double Pitch, double Untouched, double Dt);

	/** Degrees from the view to the line between the two monsters at which the rival is seen Aside of the middle */
	KAIJU_API double PastRival(const FLockOnStats& Stats, double Distance, double Behind);

	/**
	 * Where a monster goes when its player pushes the stick straight ahead while the view is locked on: at the rival, although
	 * the view looks past it. Fades out as the rival comes close or leaves the picture, so the way never jumps.
	 */
	KAIJU_API double Ahead(const FLockOnStats& Stats, double Yaw, const FVector2D& ToRival, double Untouched);

	/**
	 * Room for the highest of some points. Each is given by how far it is ahead of the camera and how far above it. HalfView goes
	 * from the middle of the picture to its upper edge, in degrees.
	 */
	KAIJU_API FHeadRoom HeadRoom(TConstArrayView<FVector2D> Points, double Pitch, double HalfView);

	/** From the middle of the picture to its upper edge, for a field of view from side to side */
	KAIJU_API double HalfViewUp(double FieldOfView, double Aspect);

	/** Camera position relative to the monster's feet, in metres. */
	KAIJU_API FVector Offset(const FMonsterCameraStats& Stats, double Yaw, double Pitch, double FieldOfView);
}
