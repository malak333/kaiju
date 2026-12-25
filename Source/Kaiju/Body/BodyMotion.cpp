#include "Body/BodyMotion.h"

namespace
{
	/** Metres of rock around the joints of a curled body */
	constexpr double BallFlesh = 4.5;
	/** A body that moved further than this in one frame was put there, in metres. */
	constexpr double Jumped = 30.0;
	/** Thrown forwards, by no more than 60 degrees to either side, it comes down on its face, and otherwise on its back. */
	constexpr double Forwards = 0.5;

	double Ease(double Share) { return FMath::SmoothStep(0.0, 1.0, Share); }
	double Share(double Value, double From, double To) { return FMath::Clamp((Value - From) / FMath::Max(To - From, 1e-6), 0.0, 1.0); }
}

void FBodySpring::Step(double Target, double Rhythm, double Damping, double Dt)
{
	const double Pull = UE_DOUBLE_TWO_PI * Rhythm;
	for (int32 Parts = FMath::Max(1, FMath::CeilToInt(Dt * 120.0)), I = 0; I < Parts; ++I)
	{
		const double Small = Dt / Parts;
		// Implicit, so it can never blow up.
		Speed = (Speed + (Target - At) * Pull * Pull * Small) / (1.0 + 2.0 * Damping * Pull * Small + Pull * Pull * Small * Small);
		At += Speed * Small;
	}
}

void FBodyMotion::Start(const FMonsterRig& InRig, const FMonsterBodyStats& Stats, const FBodyInput& Input)
{
	*this = FBodyMotion();
	Rig = InRig;
	for (const FMonsterLeg& Leg : Stats.Legs)
	{
		Homes.Add(KaijuRules::HomeOf(Rig, Leg));
	}
	Action.Reset(Rig.Names.Num());
	ActionFrom = Action;
	LastVelocity = Input.Velocity;
	LastRolled = Input.Rolled;
	FGaitBody Body;
	Body.Feet = Input.Feet;
	Body.Yaw = Input.Yaw;
	Body.Homes = Homes;
	KaijuRules::PlantFeet(Gait, Stats.Gait, Body);
}

void FBodyMotion::Step(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input,
	TFunctionRef<double(const FVector&)> Ground, double Dt, FBodyEvents& Events)
{
	if (Dt <= 0.0)
	{
		return;
	}
	if (Fight.State != EMonsterState::Fallen && Fight.GivesWay())
	{
		// The body lies there from now on, however far it still slides. She would stand in the street for seconds after the last blow.
		FMonsterFight Down = Fight;
		Down.State = EMonsterState::Fallen;
		Step(Stats, FightStats, Down, Input, Ground, Dt, Events);
		return;
	}
	Time += Dt;
	SwingPeak = Stats.SwingPeak;
	// She lands on her feet even when she is beaten, and only then do they give way.
	const bool bGivesWay = Fight.State == EMonsterState::Fallen && LastState == EMonsterState::Launched && Stats.DownTilt < Stats.FallenTilt;
	StepAction(Stats, FightStats, Fight, Input, Dt, Events);
	StepTilt(Stats, FightStats, Fight, Input, Dt);
	StepRoot(Stats, FightStats, Fight, Input, Dt);
	Anger = FMath::Lerp(Input.Anger, Anger, FMath::Exp(-3.0 * Dt));

	FGaitBody Body;
	Body.Feet = Input.Feet;
	Body.Yaw = Input.Yaw;
	Body.Velocity = FVector2D(Input.Velocity);
	Body.YawRate = Input.YawRate;
	Body.Homes = Homes;
	const bool bJumped = Gait.Feet.Num() > 0 && FVector::Dist(Gait.Feet[0].Place, Input.Feet) > Jumped + Homes[0].Size();
	// In a long frame it can land and start to rise at once.
	const bool bDown = (Fight.State == EMonsterState::Launched && Fight.bTouchedDown) || Fight.State == EMonsterState::GettingUp
		|| Fight.State == EMonsterState::Pinned || Fight.State == EMonsterState::Fallen;
	const bool bFlying = (Fight.State == EMonsterState::Launched && !Fight.bTouchedDown) || Input.bLeaps;
	if (bFlying && OnFeet > 0.0 && !bJumped)
	{
		// The feet are still being torn off the ground.
	}
	else if (Fight.State == EMonsterState::Launched || Fight.State == EMonsterState::Held || Input.bLeaps || OnFeet <= 0.0 || Tilt > 45.0 || bJumped)
	{
		// The feet go where the body goes until it stands again.
		KaijuRules::PlantFeet(Gait, Stats.Gait, Body);
	}
	else
	{
		TArray<int32> Landed;
		KaijuRules::StepGait(Gait, Stats.Gait, Body, Ground, Dt, Landed);
		for (const int32 Foot : Landed)
		{
			Events.Steps.Add(Gait.Feet[Foot].Place);
			Sink.Speed -= Stats.StepSink * UE_DOUBLE_TWO_PI * 1.6 / FMath::Max(1, Homes.Num() / 2);
		}
	}
	Events.bCameDown |= (bDown && !bWasDown) || bGivesWay;
	bWasDown = bDown;
	if (Events.bCameDown)
	{
		Sink.Speed -= Stats.StepSink * 20.0;
	}

	// The body answers late to every change of speed: that delay is most of what reads as weight.
	const FRotator Facing(0.0, Input.Yaw, 0.0);
	const FVector Push = bJumped || !Input.bOnGround ? FVector::ZeroVector : Facing.UnrotateVector((Input.Velocity - LastVelocity) / Dt);
	LastVelocity = Input.Velocity;
	LeanAhead.Step(FMath::Clamp(Push.X * Stats.Lean, -Stats.LeanMost, Stats.LeanMost), Stats.Rhythm, 0.7, Dt);
	LeanAside.Step(FMath::Clamp(Push.Y * Stats.Lean, -Stats.LeanMost, Stats.LeanMost), Stats.Rhythm, 0.7, Dt);
	TailAside.Step(FMath::Clamp(-Input.YawRate * 0.25, -35.0, 35.0), Stats.Rhythm * 0.7, 0.5, Dt);
	Speeding.Step(FMath::Clamp(Input.Velocity.Size2D() / Stats.FastSpeed, 0.0, 1.0), Stats.Rhythm, 1.0, Dt);
	Sink.Step(0.0, 1.6, 0.55, Dt);

	TArray<FStanceFoot, TInlineAllocator<4>> Feet;
	for (const FGaitFoot& Foot : Gait.Feet)
	{
		FStanceFoot& To = Feet.AddDefaulted_GetRef();
		To.Place = Facing.UnrotateVector(Foot.Place - Input.Feet);
		To.Yaw = FRotator::NormalizeAxis(Foot.Yaw - Input.Yaw);
		To.Load = Foot.bDown ? 1.0 : FMath::Max(1.0 - Foot.Swing / 0.3, Share(Foot.Swing, 0.5, 1.0));
		To.Raised = Foot.bDown ? 0.0 : FMath::Sin(UE_DOUBLE_PI * Foot.Swing);
	}

	FPoseLayer Layer = Action;
	AddWalk(Stats, Input, Feet, Layer);
	if (Anger > 0.01)
	{
		const FPoseLayer Angry = KaijuRules::ToLayer(Rig, Stats.AngryPose);
		for (int32 I = 0; I < Layer.Turns.Num(); ++I)
		{
			Layer.Turns[I] = Layer.Turns[I] * FQuat::Slerp(FQuat::Identity, Angry.Turns[I], Anger * (1.0 - Curl));
		}
		Layer.Shift += Angry.Shift * Anger * OnFeet;
	}
	if (Strain > 0.0)
	{
		// The whole body trembles with what it holds back.
		const double Shake = Strain * Strain * 2.2;
		Turn(Layer, TEXT("chest"), FRotator(FMath::Sin(Time * 61.0) * Shake * 0.5, FMath::Sin(Time * 47.0) * Shake * 0.5, 0.0));
		Turn(Layer, TEXT("upperarm_r"), FRotator(FMath::Sin(Time * 71.0) * Shake, 0.0, FMath::Sin(Time * 53.0) * Shake));
	}

	const FTransform Root = RootOf(Stats, Input);
	KaijuRules::SolveStance(Rig, Stats, Layer, Root, Feet, OnFeet, Stance);
	if (Curl > 0.0)
	{
		// He isn't quite round: whatever is lowest right now is what he rolls over.
		double Lowest = 1e9;
		for (int32 I = 1; I < Stance.Joints.Num(); ++I)
		{
			Lowest = FMath::Min(Lowest, Stance.Joints[I].Z - BallFlesh);
		}
		const double Rise = -Lowest * FMath::Min(1.0, Curl * 3.0) * (1.0 - OnFeet);
		for (FVector& Joint : Stance.Joints)
		{
			Joint.Z += Rise;
		}
	}
}

void FBodyMotion::StepAction(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, double Dt, FBodyEvents& Events)
{
	const FMonsterStrike* Strike = Fight.Strike(FightStats);
	const bool bNew = Fight.State != LastState || (Strike && (Fight.Move != LastMove || Fight.StrikeIndex != LastStrike || Fight.StrikeTime < LastTime))
		|| (Fight.State == EMonsterState::Flinching && Fight.StateTime > LastTime);
	const double Before = bNew ? 0.0 : LastTime;
	if (bNew)
	{
		ActionFrom = Action;
		ActionTime = 0.0;
		LastPart = EPart::None;
		LongFlinch = FMath::Max(0.1, Fight.StateTime);
	}
	bLaunched = Fight.State == EMonsterState::Launched && (LastState != EMonsterState::Launched || (bWasDown && !Fight.bTouchedDown));
	ActionTime += Dt;
	LastState = Fight.State;
	LastMove = Fight.Move;
	LastStrike = Fight.StrikeIndex;
	LastTime = Strike ? Fight.StrikeTime : Fight.StateTime;
	Strain = 0.0;

	FPoseLayer Rest;
	Rest.Reset(Rig.Names.Num());
	const FMonsterPose& Down = TiltWay.X > Forwards && !Stats.FacePose.Bones.IsEmpty() ? Stats.FacePose : Stats.DownPose;
	const auto Go = [this](const FPoseLayer& To, double Seconds) { Action = KaijuRules::BlendLayers(ActionFrom, To, Ease(Share(ActionTime, 0.0, Seconds))); };

	switch (Fight.State)
	{
	case EMonsterState::Attacking:
	case EMonsterState::Acting:
		if (Strike)
		{
			StepMove(FightStats, Fight, Input, bNew, Before, Events);
		}
		break;
	case EMonsterState::Flinching:
	{
		const FPoseLayer Hurt = KaijuRules::ToLayer(Rig, Stats.FlinchPose);
		const double Snap = FMath::Min(0.08, LongFlinch * 0.4);
		Action = ActionTime < Snap ? KaijuRules::BlendLayers(ActionFrom, Hurt, Ease(ActionTime / Snap))
			: KaijuRules::BlendLayers(Hurt, Rest, Ease(Share(ActionTime, Snap, LongFlinch)));
		break;
	}
	case EMonsterState::Shoved:
		Go(KaijuRules::ToLayer(Rig, Stats.ShovedPose), 0.12);
		break;
	case EMonsterState::Staggered:
	{
		// Thrown off balance at once, and only just steady again when it can move.
		const FPoseLayer Reeling = KaijuRules::ToLayer(Rig, Stats.StaggerPose);
		Action = ActionTime < 0.16 ? KaijuRules::BlendLayers(ActionFrom, Reeling, Ease(ActionTime / 0.16)) : KaijuRules::BlendLayers(Rest, Reeling, Ease(Share(Fight.StateTime, 0.0, 0.45)));
		break;
	}
	case EMonsterState::Held:
		Go(KaijuRules::ToLayer(Rig, Input.bDragged ? Stats.DraggedPose : Stats.LiftedPose), 0.25);
		break;
	case EMonsterState::Launched:
		// Down is a change of its own: blend on from wherever the flight left the body.
		if (Fight.bTouchedDown && !bWasDown)
		{
			ActionFrom = Action;
			ActionTime = 0.0;
		}
		Go(KaijuRules::ToLayer(Rig, Fight.bTouchedDown ? Down : Stats.FlyingPose), Fight.bTouchedDown ? 0.3 : 0.25);
		break;
	case EMonsterState::Fallen:
		Go(KaijuRules::ToLayer(Rig, Stats.FallenPose.Bones.IsEmpty() ? Down : Stats.FallenPose), 0.45);
		break;
	case EMonsterState::Pinned:
		Go(KaijuRules::ToLayer(Rig, Down), 0.25);
		break;
	case EMonsterState::GettingUp:
		Go(Rest, FightStats.GetUpTime);
		break;
	default:
		Go(Rest, 0.35);
		break;
	}
	const double Wanted = Fight.State == EMonsterState::Free ? 0.0 : 1.0;
	Busy = FMath::Lerp(Wanted, Busy, FMath::Exp(-7.0 * Dt));
}

void FBodyMotion::StepMove(const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, bool bNew, double Before, FBodyEvents& Events)
{
	const FMonsterStrike& Strike = *Fight.Strike(FightStats);
	const FMonsterSpecial* Special = FightStats.Special(Fight.Move);
	const EMoveKind Kind = FightStats.KindOf(Fight.Move);
	const bool bCharges = Strike.ChargeBonus > 0.f;
	const double At = Fight.StrikeTime;
	const double Swing = Strike.SwingStart();
	const double End = Strike.WindUp + Strike.Active;
	// A jab or a bite is there when it counts, and stays there a moment. A heavy blow sweeps on through whatever it hits.
	const double Arrives = Kind == EMoveKind::Blows && Fight.Attack == EStrikeClass::Light ? Strike.WindUp + Strike.Active * 0.3 : End;

	const EPart Part = Fight.bHolding ? (bCharges ? EPart::Charge : EPart::Hold) : At < Swing ? EPart::Back : At < End ? EPart::Through : EPart::After;
	if (Part != LastPart && LastPart != EPart::None)
	{
		ActionFrom = Action;
		ActionTime = 0.0;
	}
	LastPart = Part;

	// A swing is heard so that its loudest moment is the blow. One that may be held back waits until it is let go.
	const bool bHeard = Kind == EMoveKind::Blows || Kind == EMoveKind::Landslide || Kind == EMoveKind::Hurl || Kind == EMoveKind::Drag;
	const double Peak = Fight.Attack == EStrikeClass::Light ? SwingPeak.X : SwingPeak.Y;
	const double Heard = FMath::Max(bCharges ? Swing : 0.0, Strike.WindUp - Peak);
	if (bHeard && !Fight.bHolding && At >= Heard && (Before < Heard || (bNew && Heard == 0.0) || (Before == Heard && bCharges && bWasHolding)))
	{
		Events.bSwung = true;
		Events.SwungFrom = FMath::Max(0.0, Peak - (Strike.WindUp - Heard));
	}
	bWasHolding = Fight.bHolding;

	FPoseLayer Rest;
	Rest.Reset(Rig.Names.Num());
	const auto Layer = [this](const FMonsterPose& Pose) { return KaijuRules::ToLayer(Rig, Pose); };
	switch (Part)
	{
	case EPart::Back:
		// Fast at first, so the press shows at once, then it hangs there.
		Action = KaijuRules::BlendLayers(ActionFrom, Layer(Strike.WindUpPose), 1.0 - FMath::Cube(1.0 - Share(At, 0.0, Swing)));
		break;
	case EPart::Charge:
		// Winding up further and further, and shaking with it.
		Strain = Share(Fight.HoldTime, 0.0, Strike.Hold);
		Action = KaijuRules::BlendLayers(ActionFrom, Layer(Strike.HoldPose), 1.0 - FMath::Square(1.0 - Strain));
		break;
	case EPart::Through:
		Action = KaijuRules::BlendLayers(ActionFrom, Layer(Strike.StrikePose), FMath::Pow(Share(At, Swing, Arrives), 1.3));
		break;
	case EPart::Hold:
	{
		const bool bLeft = Kind == EMoveKind::Drag && Input.GripSide < 0.0;
		Action = KaijuRules::BlendLayers(ActionFrom, Layer(bLeft ? KaijuRules::Mirror(Strike.HoldPose) : Strike.HoldPose), Ease(Share(Fight.HoldTime, 0.0, Kind == EMoveKind::Hurl ? Strike.Hold * 0.5 : 0.16)));
		if (Kind == EMoveKind::Hurl)
		{
			// Back over the head a little further, and then down and through.
			Action = KaijuRules::BlendLayers(Action, Layer(Special->EndPose), FMath::Pow(Share(Fight.HoldTime, Strike.Hold * 0.62, Strike.Hold), 1.6));
		}
		else if (Input.bLeaps && !Special->EndPose.Bones.IsEmpty())
		{
			// On the way down the legs reach for the ground.
			LandingShare = FMath::Max(LandingShare, Ease(Share(-Input.Velocity.Z, 0.0, 14.0)));
			Action = KaijuRules::BlendLayers(Action, Layer(Special->EndPose), LandingShare);
		}
		break;
	}
	default:
		if (Special && !Input.bLeaps && Special->Strike.Hold <= 0.f && !Special->EndPose.Bones.IsEmpty())
		{
			// Rising out of it before it settles
			const FPoseLayer Up = Layer(Special->EndPose);
			const double Over = Share(At, End, Strike.Length());
			Action = Over < 0.4 ? KaijuRules::BlendLayers(ActionFrom, Up, Ease(Over / 0.4)) : KaijuRules::BlendLayers(Up, Rest, Ease(Share(Over, 0.5, 1.0)));
			break;
		}
		// It takes a moment to stop what it started.
		Action = KaijuRules::BlendLayers(ActionFrom, Rest, Ease(Share(At, End + Strike.Recovery * 0.25, Strike.Length())));
		break;
	}
	if (Part != EPart::Hold)
	{
		LandingShare = 0.0;
	}
}

void FBodyMotion::StepRoot(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, double Dt)
{
	const FMonsterSpecial* Roll = Fight.Doing(FightStats, EMoveKind::Roll);
	const bool bRolls = Roll && Fight.bHolding;
	const double Round = FMath::RadiansToDegrees(1.0 / Stats.BallRadius);
	if (bRolls)
	{
		// No slipping: it turns exactly as far as it gets.
		Spin += Input.Velocity.Size2D() * Round * Dt;
		SpinFrom = Spin;
		Curl = FMath::Min(1.0, Curl + Dt / 0.2);
	}
	else if (Roll && Fight.StrikeTime < Roll->Strike.WindUp)
	{
		Curl = Ease(Share(Fight.StrikeTime, Roll->Strike.WindUp * 0.4, Roll->Strike.WindUp)) * 0.6;
	}
	else if (Curl > 0.0)
	{
		// Out of it the way it was turning, onto the feet.
		if (bCurled)
		{
			SpinGoal = FMath::CeilToDouble((SpinFrom + 40.0) / 360.0) * 360.0;
		}
		Curl = FMath::Max(0.0, Curl - Dt / (Roll ? Roll->Strike.Recovery * 0.8 : 0.25));
		Spin = FMath::Lerp(SpinGoal, SpinFrom, Ease(Curl));
	}
	else
	{
		Spin = SpinFrom = 0.0;
	}
	bCurled = bRolls;

	const bool bRears = Fight.Doing(FightStats, EMoveKind::WallKick) && !Fight.bHolding && !Input.bOnGround;
	const double Along = FMath::RadiansToDegrees(FMath::Atan2(Input.Velocity.Z, FMath::Max(10.0, Input.Velocity.Size2D())));
	Pitch.Step(bRears ? (double)Stats.WallPitch : Input.bLeaps ? Along * Stats.LeapPitch : 0.0, bRears ? 3.5 : 2.5, 0.8, Dt);
	// A leap to the side leans that way.
	const double Aside = FRotator(0.0, Input.Yaw, 0.0).UnrotateVector(Input.Velocity).Y;
	Bank.Step(Input.bLeaps ? FMath::Clamp(Aside / 50.0, -1.0, 1.0) * Stats.LeapBank : 0.0, 3.0, 0.75, Dt);
}

FTransform FBodyMotion::RootOf(const FMonsterBodyStats& Stats, const FBodyInput& Input) const
{
	if (Tilt > 0.01)
	{
		// Turned over about its own middle, which comes down to lie on its back.
		const FVector Axis = (FVector::UpVector ^ TiltWay).GetSafeNormal(UE_DOUBLE_SMALL_NUMBER, FVector::RightVector);
		const FQuat Over(Axis, FMath::DegreesToRadians(Tilt));
		const double Half = Input.Height * 0.5;
		const FVector Middle(0.0, 0.0, FMath::Lerp(Half, (double)Stats.Thickness, FMath::Sin(FMath::DegreesToRadians(FMath::Min(Tilt, 90.0)))));
		return FTransform(Over, Middle - Over.RotateVector(FVector(0.0, 0.0, Half)));
	}
	if (Curl > 0.0)
	{
		const FQuat Over = FRotator(-Spin, 0.0, 0.0).Quaternion();
		const FVector Middle = FMath::Lerp(Stats.BallMiddle, FVector(0.0, 0.0, Stats.BallRadius), Curl);
		return FTransform(Over, Middle - Over.RotateVector(Stats.BallMiddle));
	}
	if (FMath::Abs(Pitch.At) > 0.01 || FMath::Abs(Bank.At) > 0.01)
	{
		const FQuat Over = FRotator(Pitch.At, 0.0, Bank.At).Quaternion();
		const FVector Middle(0.0, 0.0, Input.Height * 0.6);
		return FTransform(Over, Middle - Over.RotateVector(Middle));
	}
	return FTransform::Identity;
}

void FBodyMotion::StepTilt(const FMonsterBodyStats& Stats, const FMonsterFightStats& FightStats, const FMonsterFight& Fight, const FBodyInput& Input, double Dt)
{
	// Its head still points the same way after it has rolled over.
	TiltWay = TiltWay.RotateAngleAxis(LastRolled - Input.Rolled, FVector::UpVector);
	LastRolled = Input.Rolled;
	bFell = Fight.State == EMonsterState::Fallen || (bFell && Fight.State == EMonsterState::GettingUp);
	const double Lying = bFell ? Stats.FallenTilt : Stats.DownTilt;
	if (Fight.State == EMonsterState::Launched)
	{
		const FVector Way = FRotator(0.0, Input.Yaw, 0.0).UnrotateVector(Input.Velocity.GetSafeNormal2D());
		// Only once: along a wall it may come down in another direction.
		if (bLaunched && !Way.IsNearlyZero())
		{
			TiltWay = Way;
		}
		// On the way down it is already turning towards how it will land.
		const bool bRising = !Fight.bTouchedDown && Input.Velocity.Z > 0.0;
		Tilt = FMath::Lerp((double)(bRising ? Stats.FlyingTilt : Stats.DownTilt), Tilt, FMath::Exp(-(Fight.bTouchedDown ? 9.0 : 4.0) * Dt));
	}
	else if (Fight.State == EMonsterState::Held && Input.bDragged)
	{
		// Head first, on its back or on its face, whichever way it was standing.
		TiltWay = FRotator(0.0, Input.Yaw, 0.0).UnrotateVector(Input.DragWay);
		Tilt = FMath::Lerp((double)Stats.DragTilt, Tilt, FMath::Exp(-8.0 * Dt));
	}
	else if (Fight.State == EMonsterState::Held)
	{
		Tilt = FMath::Lerp((double)Stats.LiftTilt, Tilt, FMath::Exp(-7.0 * Dt));
		TiltWay = FVector::RightVector;
	}
	else if (Fight.State == EMonsterState::Pinned || Fight.State == EMonsterState::Fallen)
	{
		const FVector Way = FRotator(0.0, Input.Yaw, 0.0).UnrotateVector(Input.Velocity.GetSafeNormal2D());
		if (bFell && Stats.DownTilt < Stats.FallenTilt)
		{
			// Legs that hold in every landing give way to the side that the pose lies on.
			TiltWay = FVector::RightVector;
		}
		else if (!Way.IsNearlyZero() && Tilt < 30.0)
		{
			// Flat on its face, the way the building came. Who lies already stays as it is.
			TiltWay = Way;
		}
		Tilt = FMath::Lerp(Lying, Tilt, FMath::Exp(-(bFell ? 5.0 : 9.0) * Dt));
	}
	else if (Fight.State == EMonsterState::GettingUp)
	{
		const double Left = FMath::Clamp(Fight.StateTime / FightStats.GetUpTime, 0.0, 1.0);
		Tilt = FMath::Min(Tilt, Lying * Ease(Share(Left, 0.1, 0.9)));
	}
	else
	{
		Tilt *= FMath::Exp(-8.0 * Dt);
	}

	const bool bLies = Fight.State == EMonsterState::Launched || Fight.State == EMonsterState::Pinned || Fight.State == EMonsterState::Fallen;
	const double Off = FMath::RadiansToDegrees(FMath::Atan2(TiltWay.Y, TiltWay.X));
	Askew = !bLies || Stats.DownTilt < Stats.FallenTilt ? 0.0 : TiltWay.X > Forwards ? Off : Off - FMath::Sign(Off) * 180.0;

	const FMonsterSpecial* Roll = Fight.Doing(FightStats, EMoveKind::Roll);
	const bool bCurls = Roll && (Fight.bHolding || (Curl > 0.3 && Fight.StrikeTime >= Roll->Strike.WindUp));
	const bool bInAir = (Fight.State == EMonsterState::Launched && !Fight.bTouchedDown) || Input.bLeaps || Input.bLifted || Input.bDragged || bCurls;
	const double Wanted = bInAir ? 0.0 : 1.0 - FMath::Clamp(Tilt / 45.0, 0.0, 1.0);
	OnFeet += FMath::Clamp(Wanted - OnFeet, -10.0 * Dt, 5.0 * Dt);
	OnFeet = OnFeet > 0.999 ? 1.0 : OnFeet;
}

void FBodyMotion::Turn(FPoseLayer& Layer, FName Bone, const FRotator& By) const
{
	const int32 Index = Rig.Find(Bone);
	if (Index != INDEX_NONE)
	{
		Layer.Turns[Index] = Layer.Turns[Index] * By.Quaternion();
	}
}

void FBodyMotion::AddWalk(const FMonsterBodyStats& Stats, const FBodyInput& Input, TConstArrayView<FStanceFoot> Feet, FPoseLayer& Layer) const
{
	const double Calm = (1.0 - Busy) * OnFeet;
	const double Fast = Speeding.At;
	const double Reach = Stats.Gait.MostReach;
	const auto Ahead = [&](int32 Foot) { return FMath::Clamp((Feet[Foot].Place.X - Homes[Foot].X) / Reach, -1.3, 1.3); };

	double Left = 0.0;
	double Right = 0.0;
	double LeftUp = 0.0;
	double RightUp = 0.0;
	double Front = 0.0;
	double Hind = 0.0;
	for (int32 I = 0; I < Feet.Num(); ++I)
	{
		const double Part = 2.0 / Feet.Num();
		(Homes[I].Y < 0.0 ? Left : Right) += Ahead(I) * Part;
		(Homes[I].Y < 0.0 ? LeftUp : RightUp) += Feet[I].Raised * Part;
		(Stats.Legs[I].bFront ? Front : Hind) += Ahead(I) * Part;
	}
	const double Lead = Left - Right;
	const double Over = LeftUp - RightUp;
	// Anger breathes twice as fast, and deeper.
	const double Breathing = FMath::Lerp(FMath::Sin(Time / Stats.BreathTime * UE_DOUBLE_TWO_PI), 2.0 * FMath::Sin(Time / Stats.BreathTime * 2.0 * UE_DOUBLE_TWO_PI), Anger)
		* Stats.Breath * (1.0 - 0.6 * Fast);

	Layer.Shift.Z += (Sink.At - FMath::Lerp(Stats.Crouch.X, Stats.Crouch.Y, Fast)) * OnFeet;
	Layer.Shift.Y += Over * Stats.Sway * OnFeet;
	const double Ahead2 = -(LeanAhead.At + Stats.RunLean * Fast) * OnFeet;
	const double Aside = (LeanAside.At + Over * Stats.SwayRoll) * OnFeet;

	if (Feet.Num() == 2)
	{
		const double Twist = Lead * Stats.Twist * OnFeet;
		Turn(Layer, TEXT("pelvis"), FRotator(Ahead2 * 0.3, Twist, Aside * 0.4));
		Turn(Layer, TEXT("spine"), FRotator(Ahead2 * 0.4, -Twist * 0.8, Aside * 0.3));
		Turn(Layer, TEXT("chest"), FRotator(Ahead2 * 0.3 + Breathing, -Twist * 1.4 * (1.0 - Busy * 0.7), -Over * Stats.SwayRoll * 0.4));
		// The head stays with where it is going.
		Turn(Layer, TEXT("head"), FRotator(-Ahead2 * 0.8 - Breathing, Twist * 1.2, -Aside * 0.5));

		// Arms swing against the legs, and hang back when the body lurches ahead.
		const double Swing = Lead * 0.5 * Stats.ArmSwing * Calm;
		const double Lag = -LeanAhead.At * 0.8 * Calm;
		const double Bent = Fast * 18.0 * Calm;
		Turn(Layer, TEXT("upperarm_r"), FRotator(Swing + Lag - Ahead2 * 0.7, 0.0, -Breathing));
		Turn(Layer, TEXT("upperarm_l"), FRotator(-Swing + Lag - Ahead2 * 0.7, 0.0, Breathing));
		Turn(Layer, TEXT("forearm_r"), FRotator(FMath::Max(0.0, Swing) * 0.7 + Bent, 0.0, 0.0));
		Turn(Layer, TEXT("forearm_l"), FRotator(FMath::Max(0.0, -Swing) * 0.7 + Bent, 0.0, 0.0));
		return;
	}

	// Four legs: the back gathers as the feet come together under it and stretches as they part.
	const double Gather = FMath::Clamp(Hind - Front, -1.5, 1.5) * Stats.Flex * Fast * OnFeet;
	const double Reaching = Lead * Stats.Twist * OnFeet;
	Turn(Layer, TEXT("pelvis"), FRotator(Gather * 0.7 + Ahead2 * 0.25, Reaching * 0.5, Aside * 0.6));
	Turn(Layer, TEXT("spine"), FRotator(-Gather * 0.9 + Breathing * 0.3, FMath::Clamp(Input.YawRate * 0.06, -10.0, 10.0), Aside * 0.2));
	Turn(Layer, TEXT("chest"), FRotator(-Gather * 0.4 + Ahead2 * 0.25, FMath::Clamp(Input.YawRate * 0.06, -10.0, 10.0) - Reaching * 0.5, Aside * 0.2));
	// Running, the neck stretches out low; the head stays level and looks into the turn.
	Turn(Layer, TEXT("neck"), FRotator(Gather * 0.3 - 16.0 * Fast + Breathing - Ahead2 * 0.3, FMath::Clamp(Input.YawRate * 0.1, -18.0, 18.0), -Aside * 0.4));
	Turn(Layer, TEXT("head"), FRotator(Gather * 0.3 + 13.0 * Fast - Breathing, FMath::Clamp(Input.YawRate * 0.06, -10.0, 10.0), -Aside * 0.4));
	Turn(Layer, TEXT("jaw"), FRotator(-9.0 * Fast * Calm, 0.0, 0.0));
	// The tail streams out behind at speed and swings wide in a turn.
	static const FName Tail[] = { TEXT("tail_1"), TEXT("tail_2"), TEXT("tail_3"), TEXT("tail_4") };
	for (int32 I = 0; I < 4; ++I)
	{
		const double Wave = FMath::Sin(Time * (1.3 + 5.0 * Fast) - I * 0.9) * (2.0 + 3.0 * Fast);
		Turn(Layer, Tail[I], FRotator(-(I < 3 ? 13.0 : 4.0) * Fast - Gather * 0.3 + Wave * 0.5, TailAside.At * 0.5 + Wave, 0.0));
	}
}
