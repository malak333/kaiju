#pragma once

#include "Body/GaitRules.h"
#include "Rules/MonsterPose.h"
#include "PoseRules.generated.h"

/** One leg, from the hip or shoulder down. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterLeg
{
	GENERATED_BODY()

	/** Upper leg, lower leg and foot. A hind leg that walks on its toes has a fourth. */
	UPROPERTY(EditAnywhere, Category = "Leg")
	TArray<FName> Bones;

	/** Metres from the last joint forward to where the foot rolls off the ground. Only without a fourth bone. */
	UPROPERTY(EditAnywhere, Category = "Leg")
	float Toe = 0.f;

	/** Share of the foot's reach that the shoulder glides along with it. */
	UPROPERTY(EditAnywhere, Category = "Leg")
	float Glide = 0.f;

	/** On the front of a four-legged body, so it lowers the chest and not the hips. */
	UPROPERTY(EditAnywhere, Category = "Leg")
	bool bFront = false;
};

/** How a monster carries itself. Degrees, metres and seconds. */
USTRUCT(BlueprintType)
struct KAIJU_API FMonsterBodyStats
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, Category = "Walk", meta = (ShowOnlyInnerProperties))
	FGaitStats Gait;

	UPROPERTY(EditAnywhere, Category = "Walk")
	TArray<FMonsterLeg> Legs;

	/** How far the hips stay below the rest pose, standing and at FastSpeed. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	FVector2D Crouch = FVector2D(0.5, 1.5);

	/** m/s */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float FastSpeed = 25.f;

	/** How far the heel comes up as the foot falls behind, and how far the foot hangs while it swings. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float HeelRise = 35.f;

	UPROPERTY(EditAnywhere, Category = "Walk")
	float Droop = 15.f;

	/** The hips turn with the front foot, and the chest against them. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float Twist = 6.f;

	UPROPERTY(EditAnywhere, Category = "Walk")
	float ArmSwing = 20.f;

	/** The body moves over the foot it stands on: metres, and degrees of roll. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float Sway = 1.f;

	UPROPERTY(EditAnywhere, Category = "Walk")
	float SwayRoll = 3.f;

	/** A four-legged back bends this much as the feet gather, and stretches as they part. */
	UPROPERTY(EditAnywhere, Category = "Walk")
	float Flex = 0.f;

	/** Leans forward this much at FastSpeed. */
	UPROPERTY(EditAnywhere, Category = "Weight")
	float RunLean = 8.f;

	/** Degrees of lean for each m/s² it speeds up, brakes or turns, up to LeanMost. */
	UPROPERTY(EditAnywhere, Category = "Weight")
	float Lean = 0.8f;

	UPROPERTY(EditAnywhere, Category = "Weight")
	float LeanMost = 12.f;

	/** How quickly the body answers, in swings per second. Lower is heavier. */
	UPROPERTY(EditAnywhere, Category = "Weight")
	float Rhythm = 1.2f;

	/** Metres the body sinks as a foot takes its weight. */
	UPROPERTY(EditAnywhere, Category = "Weight")
	float StepSink = 1.f;

	UPROPERTY(EditAnywhere, Category = "Weight")
	float BreathTime = 5.f;

	UPROPERTY(EditAnywhere, Category = "Weight")
	float Breath = 1.5f;

	/** Seconds into the sound of a light and of a heavy swing at which it is loudest. That moment is played as the blow lands. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	FVector2D SwingPeak = FVector2D(0.5, 0.5);

	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose FlinchPose;

	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose ShovedPose;

	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose FlyingPose;

	/** After it has come down, until it gets up. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose DownPose;

	/** The same on its face. Left empty, it makes no difference. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose FacePose;

	/** Out of health, on the ground. Left empty, it lies as it does after a landing. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose FallenPose;

	/** Open after a missed Pounce or a run into something solid */
	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose StaggerPose;

	/** Lifted by a rival, and dragged along the street by one */
	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose LiftedPose;

	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose DraggedPose;

	/** Added to every other pose while it is enraged or unchained. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	FMonsterPose AngryPose;

	/** Curled up to roll: the middle of the ball, in the space of the resting body, and how big it is. Metres. */
	UPROPERTY(EditAnywhere, Category = "Moves")
	FVector BallMiddle = FVector(0.0, 0.0, 25.0);

	UPROPERTY(EditAnywhere, Category = "Moves")
	float BallRadius = 15.f;

	/** How much of the way it flies the body points along, in a leap. */
	UPROPERTY(EditAnywhere, Category = "Moves")
	float LeapPitch = 0.8f;

	/** Degrees it leans into a leap straight to the side. */
	UPROPERTY(EditAnywhere, Category = "Moves")
	float LeapBank = 20.f;

	/** Degrees it rears up against a wall it is about to kick off. */
	UPROPERTY(EditAnywhere, Category = "Moves")
	float WallPitch = 50.f;

	/** How far it is thrown over while flying, and once it is down. 90 is lying flat. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	float FlyingTilt = 70.f;

	UPROPERTY(EditAnywhere, Category = "Hits")
	float DownTilt = 88.f;

	/** Out of health. Whoever lands on its feet lies down on its side for this. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	float FallenTilt = 88.f;

	/** How far over it lies in a rival's hands, and in a rival's jaws */
	UPROPERTY(EditAnywhere, Category = "Hits")
	float LiftTilt = 0.f;

	UPROPERTY(EditAnywhere, Category = "Hits")
	float DragTilt = 80.f;

	/** Metres from its back to its middle. */
	UPROPERTY(EditAnywhere, Category = "Hits")
	float Thickness = 9.f;
};

/** Where the joints are at rest. Metres, x forward and y right, parents before children. */
struct FMonsterRig
{
	TArray<FName> Names;
	TArray<int32> Parents;
	TArray<FVector> Joints;

	int32 Find(FName Name) const { return Names.IndexOfByKey(Name); }
	void Add(FName Name, FName Parent, const FVector& Joint) { Parents.Add(Find(Parent)); Names.Add(Name); Joints.Add(Joint); }
};

/** Turns away from rest, bone by bone, each about its own joint and carried along by its parent. */
struct FPoseLayer
{
	TArray<FQuat> Turns;
	FVector Shift = FVector::ZeroVector;

	void Reset(int32 Bones) { Turns.Init(FQuat::Identity, Bones); Shift = FVector::ZeroVector; }
};

/** A finished pose, relative to the monster's feet and heading. */
struct FMonsterStance
{
	/** Away from rest */
	TArray<FQuat> Turns;
	TArray<FVector> Joints;
};

/** Everything the solver needs to know about one foot. */
struct FStanceFoot
{
	/** The sole, relative to the monster, and the foot's heading relative to the monster's */
	FVector Place = FVector::ZeroVector;
	double Yaw = 0.0;
	/** 1 while it carries weight, falling to 0 in the middle of a step */
	double Load = 1.0;
	/** 0 at both ends of a step, 1 in the middle */
	double Raised = 0.0;
};

namespace KaijuRules
{
	/** The same pose with left and right changed over. */
	KAIJU_API FMonsterPose Mirror(const FMonsterPose& Pose);
	KAIJU_API FPoseLayer ToLayer(const FMonsterRig& Rig, const FMonsterPose& Pose);
	KAIJU_API FPoseLayer BlendLayers(const FPoseLayer& A, const FPoseLayer& B, double Share);

	/** Where a leg's sole rests, from the middle of the feet. */
	KAIJU_API FVector HomeOf(const FMonsterRig& Rig, const FMonsterLeg& Leg);

	/**
	 * Poses the whole body. Root turns and moves everything. OnFeet is how much the legs follow the feet: 0 lets them hang.
	 * The body comes down as far as it must for every loaded foot to stay exactly where it stands.
	 */
	KAIJU_API void SolveStance(const FMonsterRig& Rig, const FMonsterBodyStats& Stats, const FPoseLayer& Layer, const FTransform& Root,
		TConstArrayView<FStanceFoot> Feet, double OnFeet, FMonsterStance& Out);

	/** The sole of a leg in a finished pose, for checking it. */
	KAIJU_API FVector SoleOf(const FMonsterRig& Rig, const FMonsterLeg& Leg, const FMonsterStance& Stance);
}
