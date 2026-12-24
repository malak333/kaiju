#pragma once

#include "CoreMinimal.h"
#include "BuildingRules.generated.h"

UENUM(BlueprintType)
enum class EBuildingClass : uint8 { Weak, Medium, Strong };

/** Leaning is a fall that another building holds up, until either of them is hit again. */
UENUM(BlueprintType)
enum class EBuildingState : uint8 { Intact, Damaged, Falling, Leaning, Rubble };

/** How much one class of building takes, and what it does to a monster. */
USTRUCT(BlueprintType)
struct KAIJU_API FBuildingToughness
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, Category = "Building")
	float Health = 80.f;

	/** It looks damaged from this share of its health down. */
	UPROPERTY(EditAnywhere, Category = "Building")
	float DamagedBelow = 0.75f;

	/** m/s a launched monster loses going through it. */
	UPROPERTY(EditAnywhere, Category = "Building")
	float SpeedLoss = 15.f;

	/** Nobody goes through it. */
	UPROPERTY(EditAnywhere, Category = "Building")
	bool bStopsDead = false;

	/** What it does to a monster it falls on. */
	UPROPERTY(EditAnywhere, Category = "Building")
	float CrushDamage = 100.f;
};

/** How buildings fall. Metres, seconds, degrees; speeds of the fall in radians per second. */
USTRUCT(BlueprintType)
struct KAIJU_API FBuildingFallStats
{
	GENERATED_BODY()

	/** k in the plan's formula: how much faster than in real life. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float Pull = 17.f;

	/** Low buildings fall as if they were a little taller, or they would be down before anyone could move. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float HeightBase = 55.f;

	UPROPERTY(EditAnywhere, Category = "Fall")
	float HeightShare = 0.7f;

	/** It groans and leans this long, however hard it was hit. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float WarnTime = 1.f;

	/** The same for a building that another one knocks over: the first already gave the warning. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float WarnTimeInChain = 0.5f;

	UPROPERTY(EditAnywhere, Category = "Fall")
	float WarnLean = 3.5f;

	/** Starting speed for each m/s of push, over the height. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float SpeedPerPush = 0.65f;

	UPROPERTY(EditAnywhere, Category = "Fall")
	float MostStartSpeed = 0.35f;

	/** Speed kept after knocking another building over. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float KeptInChain = 0.5f;

	/** Buildings in one chain reaction, the first included. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	int32 LongestChain = 3;

	/** Share of its full health a building loses when one of its own class falls against it. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float DamageFromEqual = 0.6f;

	/** The same when a weaker one does. */
	UPROPERTY(EditAnywhere, Category = "Fall")
	float DamageFromWeaker = 0.25f;

	double Stiffness(double Height) const { return HeightBase + HeightShare * Height; }
};

/** A blow to a building. Direction is where it is pushed, on the ground. */
struct FBuildingHit
{
	FVector2D Direction = FVector2D(1.0, 0.0);
	double Damage = 0.0;
	/** Speed of the blow in m/s, counted for a monster of mass 1. */
	double Push = 0.0;
	/** Metres above the ground */
	double Height = 0.0;
};

/** A turned rectangle on the ground, in metres. */
struct KAIJU_API FFootprint
{
	FVector2D Center = FVector2D::ZeroVector;
	FVector2D Half = FVector2D(20.0, 20.0);
	double Yaw = 0.0;

	FVector2D ToLocal(const FVector2D& Point) const;
	/** 0 inside */
	double Distance(const FVector2D& Point) const;
	FVector2D Nearest(const FVector2D& Point) const;
	/** Half its size along a direction */
	double HalfAlong(const FVector2D& Direction) const;
	/** From the middle to where a line in this direction leaves it */
	double EdgeAlong(const FVector2D& Direction) const;
};

/** The part of a building that tips over: where it hinges and how far it reaches. Metres. */
struct KAIJU_API FFallingPiece
{
	/** On the edge of the footprint, on the ground */
	FVector2D Hinge = FVector2D::ZeroVector;
	FVector2D Direction = FVector2D(1.0, 0.0);
	/** Height of the hinge, and of the piece above it */
	double Cut = 10.0;
	double Length = 50.0;
	double HalfWidth = 15.0;

	/** The angle from upright, in radians, at which it lies on the street. */
	double LandingAngle() const;
	/** How far it reaches once it lies there */
	double Reach() const;
	/**
	 * The angle at which it touches something standing this far ahead of the hinge. Negative if it never does.
	 * The same rule decides when it meets a building and when it reaches a monster's head.
	 */
	double AngleAtContact(double Ahead, double Height) const;
	/** How far ahead of the hinge a point is, and how far to the side. */
	FVector2D AheadAndAside(const FVector2D& Point) const;
	/** Where it first gets to a footprint, ahead of the hinge. Negative if it falls past it. */
	double AheadTo(const FFootprint& Other) const;
};

/** One fall. The same saved values always give the same fall: it only ever moves in fixed steps. */
struct KAIJU_API FBuildingFall
{
	static constexpr double Step = 1.0 / 120.0;

	/** Saved when it is hit */
	FVector2D Direction = FVector2D(1.0, 0.0);
	double StartSpeed = 0.0;
	double Height = 100.0;
	double WarnTime = 1.0;

	double Time = 0.0;
	/** Radians from upright, and radians per second */
	double Angle = 0.0;
	double Speed = 0.0;

	bool IsWarning() const { return Time < WarnTime; }
	void Advance(const FBuildingFallStats& Stats);
};

enum class EFallMeeting : uint8 { KnocksOver, Held, Stopped };

namespace KaijuRules
{
	/** One long, and never zero */
	inline FVector2D WayOf(const FVector2D& Vector) { const FVector2D Way = Vector.GetSafeNormal(); return Way.IsZero() ? FVector2D(1.0, 0.0) : Way; }

	KAIJU_API double FallStartSpeed(const FBuildingFallStats& Stats, const FBuildingHit& Hit, double BuildingHeight);

	/** Whether a monster thrown at this speed comes out on the other side. */
	KAIJU_API bool GoesThrough(const FBuildingToughness& Toughness, double Speed);

	/** What a body does to a building it is thrown into. */
	KAIJU_API double DamageToBuilding(double Speed, double Mass);

	/** A falling building touches a standing one. Chain counts the buildings that have fallen so far, the falling one included. */
	KAIJU_API EFallMeeting MeetBuilding(EBuildingClass Falling, EBuildingClass Standing, bool bStandingSurvives, int32 Chain, int32 LongestChain);

	KAIJU_API FFallingPiece MakePiece(const FFootprint& Footprint, const FVector2D& Direction, double Height, double Cut);
}
