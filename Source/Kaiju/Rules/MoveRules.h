#pragma once

#include "CoreMinimal.h"
#include "MoveRules.generated.h"

/** How one monster moves. Metres, seconds and degrees. Every value is tuned in the monster's data asset. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterMoveStats
{
	GENERATED_BODY()

	/** Sprinting speed in each gear. The first is the speed with no gear filled; a monster without gears has only that one. */
	UPROPERTY(EditAnywhere, Category = "Speed")
	TArray<float> GearSpeeds = { 25.f };

	UPROPERTY(EditAnywhere, Category = "Speed")
	float WalkSpeed = 13.f;

	/** Seconds of steady acceleration from standing to the last gear's speed. Filling the gears takes longer than this. */
	UPROPERTY(EditAnywhere, Category = "Speed")
	float TimeToTop = 2.5f;

	/** Seconds to stop from first gear, or from top speed without gears. Higher gears brake with the same force, so take longer. */
	UPROPERTY(EditAnywhere, Category = "Speed")
	float TimeToStop = 1.5f;

	UPROPERTY(EditAnywhere, Category = "Turning")
	float TurnRateAtTop = 60.f;

	UPROPERTY(EditAnywhere, Category = "Turning")
	float TurnRateStanding = 90.f;

	/** Seconds to reach the full turn rate. The turn itself starts at once. */
	UPROPERTY(EditAnywhere, Category = "Turning")
	float TurnEase = 0.22f;

	/** How fast sideways speed bleeds off, per second. Lower drifts further. */
	UPROPERTY(EditAnywhere, Category = "Turning")
	float Grip = 5.f;

	/** Seconds of sprinting to fill each gear after the first speed. */
	UPROPERTY(EditAnywhere, Category = "Gears")
	TArray<float> GearFillTimes;

	/** A gear only fills this close to the current gear's top speed. */
	UPROPERTY(EditAnywhere, Category = "Gears")
	float GearNeeds = 0.85f;

	/** Steering this far off the heading, for SharpTurnTime, costs a gear, at most once every SharpTurnRest. */
	UPROPERTY(EditAnywhere, Category = "Gears")
	float SharpTurn = 75.f;

	UPROPERTY(EditAnywhere, Category = "Gears")
	float SharpTurnTime = 0.1f;

	UPROPERTY(EditAnywhere, Category = "Gears")
	float SharpTurnRest = 1.2f;

	/** Without sprinting, a gear is lost this often. */
	UPROPERTY(EditAnywhere, Category = "Gears")
	float CoastTime = 0.5f;

	int32 TopGear() const { return FMath::Min(GearSpeeds.Num() - 1, GearFillTimes.Num()); }
	float TopSpeed() const { return GearSpeeds.Last(); }
	float Acceleration() const { return TopSpeed() / TimeToTop; }
	float Braking() const { return GearSpeeds[FMath::Min(1, GearSpeeds.Num() - 1)] / TimeToStop; }
};

/** What the player asks for. Stick is a direction in the world, at most 1 long. */
struct FMonsterMoveInput
{
	FVector2D Stick = FVector2D::ZeroVector;
	bool bSprint = false;
	bool bOnRubble = false;
	/** Shares of its speed and of its turn rate that whatever it is doing leaves it */
	double SpeedShare = 1.0;
	double TurnShare = 1.0;
	/** Times its braking, for one that digs its feet in */
	double Firmness = 1.0;
	/** The last gear, whatever happens, and twice the push to get there */
	bool bUnchained = false;
	/** Not zero: it comes round to this way as fast as it can and takes all its speed along, wherever the stick points. */
	FVector2D Swing = FVector2D::ZeroVector;
};

struct FMonsterMoveState
{
	/** m/s */
	FVector2D Velocity = FVector2D::ZeroVector;
	/** degrees, and degrees per second */
	double Yaw = 0.0;
	double YawRate = 0.0;

	int32 Gear = 0;
	/** 0 to 1 towards the next gear */
	double GearFill = 0.0;

	double SharpTurnFor = 0.0;
	double SharpTurnRest = 0.0;
	double CoastFor = 0.0;
};

namespace KaijuRules
{
	/** Degrees per second at a speed: the faster it goes, the wider it turns. */
	KAIJU_API double TurnRate(const FMonsterMoveStats& Stats, double Speed);

	/** Advances heading, velocity and gear by one step. Moving the body is up to the caller. */
	KAIJU_API void StepMove(FMonsterMoveState& State, const FMonsterMoveStats& Stats, const FMonsterMoveInput& Input, double Dt);

	/** The same for a boulder: it only ever goes where it is heading, comes round slowly, and pulling back takes speed off it. */
	KAIJU_API void StepRoll(FMonsterMoveState& State, const FVector2D& Stick, double TopSpeed, double Push, double TurnRate, double Dt);

	/** Where something that bounces off a wall goes. Normal points away from the wall; the way out always leads clear of it. */
	KAIJU_API FVector2D KickWay(const FVector2D& Coming, const FVector2D& Stick, const FVector2D& Normal);

	/** How far off a wall it has to begin to swing to end up running along it, in metres. In is how steeply it comes, from 0 to 1. */
	KAIJU_API double SwingRoom(const FMonsterMoveStats& Stats, double Speed, double In);

	/** The way along a wall, on the side where it is going already. Going straight at the wall, the stick decides. */
	KAIJU_API FVector2D AlongWall(const FVector2D& Going, const FVector2D& Stick, const FVector2D& Normal);

	/** What a wall right beside a runner leaves of the stick: never the way into it. Whoever wants to go back turns round on the open side. */
	KAIJU_API FVector2D StickBesideWall(const FVector2D& Stick, const FVector2D& Going, const FVector2D& Normal);

	/** Turns a leap towards a target close to its way: by up to Help degrees, and not at all if it is further off than that. */
	KAIJU_API double HelpAim(double Yaw, const FVector2D& ToTarget, double Help);
}
