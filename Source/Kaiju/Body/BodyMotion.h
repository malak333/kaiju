#pragma once

#include "Body/PoseRules.h"
#include "Rules/FightRules.h"

/** Swings towards a target like a weight on a spring, the same at any frame rate. */
struct FBodySpring
{
	double At = 0.0;
	double Speed = 0.0;

	/** Rhythm is swings per second; Damping 1 doesn't overshoot, less does. */
	void Step(double Target, double Rhythm, double Damping, double Dt);
};

/** What the body reacts to, taken from the movement each frame. Metres, seconds and degrees. */
struct FBodyInput
{
	FVector Feet = FVector::ZeroVector;
	double Yaw = 0.0;
	double YawRate = 0.0;
	/** m/s, in the world */
	FVector Velocity = FVector::ZeroVector;
	double Height = 50.0;
	bool bOnGround = true;
	/** In the air by its own strength, in a rival's hands, or on the ground in a rival's jaws */
	bool bLeaps = false;
	bool bLifted = false;
	bool bDragged = false;
	/** Where whoever drags it is heading, in the world */
	FVector DragWay = FVector::ForwardVector;
	/** On which side it has a rival in its jaws: 1 is right, -1 left */
	double GripSide = 1.0;
	/** Degrees that the movement has turned it round its own length so far, because it lay askew */
	double Rolled = 0.0;
	/** 0 to 1: enraged or unchained */
	double Anger = 0.0;
};

/** What happened in the body this frame, for dust, sound and shake. */
struct FBodyEvents
{
	/** Feet that landed, as places in the world in metres */
	TArray<FVector> Steps;
	/** A launched body came down. */
	bool bCameDown = false;
	/** Time to play the sound of a swing, from this many seconds into it. */
	bool bSwung = false;
	double SwungFrom = 0.0;
};

/** Turns movement and fight into a moving body. It reads the rules and never changes them. */
class KAIJU_API FBodyMotion
{
public:
	void Start(const FMonsterRig& InRig, const FMonsterBodyStats& Stats, const FBodyInput& Input);

	void Step(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input,
		TFunctionRef<double(const FVector&)> Ground, double Dt, FBodyEvents& Events);

	const FMonsterRig& GetRig() const { return Rig; }
	const FMonsterStance& GetStance() const { return Stance; }
	const FGaitState& GetGait() const { return Gait; }
	double GetOnFeet() const { return OnFeet; }
	/** Degrees it has turned over in a roll, and how far it is curled up, 0 to 1 */
	double GetSpin() const { return Spin; }
	double GetCurl() const { return Curl; }
	/** Degrees to turn round its own length until it lies on its back or on its face instead of on an arm */
	double GetAskew() const { return Askew; }

private:
	/** The part of the pose that comes from a blow or a hit. */
	void StepAction(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, double Dt, FBodyEvents& Events);
	/** The same for a move it is busy with: back, held back, through, held, and out of it. */
	void StepMove(const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, bool bNew, double Before, FBodyEvents& Events);
	/** Rolling over and over, and pointing along a leap */
	void StepRoot(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, double Dt);
	FTransform RootOf(const FMonsterBodyStats& Stats, const FBodyInput& Input) const;
	void StepTilt(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, double Dt);
	void AddWalk(const FMonsterBodyStats& Stats, const FBodyInput& Input, TConstArrayView<FStanceFoot> Feet, FPoseLayer& Layer) const;
	void Turn(FPoseLayer& Layer, FName Bone, const FRotator& By) const;

	FMonsterRig Rig;
	TArray<FVector> Homes;
	FGaitState Gait;
	FMonsterStance Stance;

	FPoseLayer Action;
	/** The pose it was in when this blow or hit began */
	FPoseLayer ActionFrom;
	EMonsterState LastState = EMonsterState::Free;
	EMonsterMove LastMove = EMonsterMove::Light;
	enum class EPart : uint8 { None, Back, Charge, Through, Hold, After };
	EPart LastPart = EPart::None;
	int32 LastStrike = 0;
	double LastTime = 0.0;
	double ActionTime = 0.0;
	double LongFlinch = 0.2;
	/** 0 walks freely, 1 is busy with a blow or a hit */
	double Busy = 0.0;

	double OnFeet = 1.0;
	double Tilt = 0.0;
	/** It lies, or gets up, because it was out of health. */
	bool bFell = false;
	/** Degrees over, in a roll, and where the uncurling body comes to rest */
	double Spin = 0.0;
	double SpinFrom = 0.0;
	double SpinGoal = 0.0;
	double Curl = 0.0;
	bool bCurled = false;
	FBodySpring Pitch;
	FBodySpring Bank;
	double Anger = 0.0;
	double LandingShare = 0.0;
	bool bWasHolding = false;
	FVector2D SwingPeak = FVector2D::ZeroVector;
	/** How hard it is holding back a charged blow, 0 to 1 */
	double Strain = 0.0;
	/** Which way it was thrown, relative to where it faces */
	FVector TiltWay = -FVector::ForwardVector;
	double Askew = 0.0;
	double LastRolled = 0.0;
	bool bWasDown = false;
	/** This launch began in this step. */
	bool bLaunched = false;

	FVector LastVelocity = FVector::ZeroVector;
	FBodySpring LeanAhead;
	FBodySpring LeanAside;
	FBodySpring Sink;
	FBodySpring TailAside;
	FBodySpring Speeding;
	double Time = 0.0;
};
