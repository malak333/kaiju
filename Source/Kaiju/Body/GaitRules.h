#pragma once

#include "CoreMinimal.h"
#include "GaitRules.generated.h"

/** How a monster steps at one speed. In between two paces it mixes them. */
USTRUCT(BlueprintType)
struct KAIJU_API FGaitPace
{
	GENERATED_BODY()

	/** m/s */
	UPROPERTY(EditAnywhere, Category = "Pace")
	float Speed = 0.f;

	/** Metres covered while every foot steps once. */
	UPROPERTY(EditAnywhere, Category = "Pace")
	float Stride = 20.f;

	/** Share of the time each foot is on the ground. */
	UPROPERTY(EditAnywhere, Category = "Pace")
	float Grounded = 0.6f;

	/** How high a foot swings, in metres. */
	UPROPERTY(EditAnywhere, Category = "Pace")
	float Lift = 3.f;

	/** When each foot lifts, as a share of the stride. */
	UPROPERTY(EditAnywhere, Category = "Pace")
	TArray<float> Order = { 0.f, 0.5f };
};

/** How a monster walks. It only decides where the feet go; speed and heading come from the movement rules. */
USTRUCT(BlueprintType)
struct KAIJU_API FGaitStats
{
	GENERATED_BODY()

	/** Slowest first. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	TArray<FGaitPace> Paces = { FGaitPace() };

	/** Strides per second when it only has to straighten its feet. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float SlowestRhythm = 0.6f;

	/** Degrees turned on the spot while every foot steps once. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float TurnPerStride = 90.f;

	/** Standing still, a foot this far out of place steps back, in metres. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float Untidy = 1.5f;

	/** A foot never stays down further from its place under the body than this, in metres. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float MostReach = 10.f;

	/** How many feet may be off the ground at once. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	int32 MostUp = 1;
};

/** Where the body is, in metres and degrees. */
struct FGaitBody
{
	FVector Feet = FVector::ZeroVector;
	double Yaw = 0.0;
	/** m/s and degrees per second */
	FVector2D Velocity = FVector2D::ZeroVector;
	double YawRate = 0.0;
	/** Where each foot stands at rest, from the middle of the feet, x forward. */
	TConstArrayView<FVector> Homes;
};

struct FGaitFoot
{
	/** The sole, in the world. It does not change at all while the foot is down. */
	FVector Place = FVector::ZeroVector;
	double Yaw = 0.0;
	bool bDown = true;

	/** The step it is taking: 0 is lifting, 1 is landing. */
	double Swing = 0.0;
	double SwingTime = 1.0;
	FVector From = FVector::ZeroVector;
	double FromYaw = 0.0;
	double Lift = 0.0;
	double Order = 0.0;
};

struct FGaitState
{
	TArray<FGaitFoot> Feet;
	/** Where it is in its stride, 0 to 1 */
	double Phase = 0.0;
	bool bStill = true;
};

namespace KaijuRules
{
	KAIJU_API FGaitPace PaceAt(const FGaitStats& Stats, double Speed);

	/** Puts every foot down in its place under the body. */
	KAIJU_API void PlantFeet(FGaitState& State, const FGaitStats& Stats, const FGaitBody& Body);

	/** Moves the feet by one step and says which ones landed. Ground gives the height of the street at a point. */
	KAIJU_API void StepGait(FGaitState& State, const FGaitStats& Stats, const FGaitBody& Body, TFunctionRef<double(const FVector&)> Ground, double Dt, TArray<int32>& Landed);
}
